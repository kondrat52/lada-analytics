"""Put the site (docs/) on AWS: upload what changed to the site's S3 bucket, refresh CloudFront, check it is live.

  deploy.py [--dry-run] [--delete] [--check PATH ...] [--host NAME] [--profile NAME]

The bucket and the distribution are the outputs of the CloudFormation stack in infra/site.yml; nothing about the
account is written here. Uploads go through the AWS CLI's `s3 sync` (a file is sent when its size differs or it is
newer than the bucket's copy), in three passes so pages and feed files carry a charset as they did on GitHub Pages.
infra/deploy-ignore.txt lists what in docs/ stays off the site (one pattern a line, relative to docs/, # comments):
drafts cut into a game's clips folder before anyone approved them.

  --dry-run   say what would be uploaded (and, with --delete, removed); change nothing
  --delete    also remove from the bucket what docs/ no longer has. Never the default: clips live only in the
              bucket and on the PC that cut them, so a docs/ without them (a fresh clone) must not empty it. The
              bucket keeps removed and replaced files for 90 days (versioning)
  --check     site paths to fetch afterwards and compare with the local file, e.g. y/games/2026-12-07-vs-br/
              (default: the home page and up to five of the pages just uploaded, game pages first)
  --host      the address to check on (default: the distribution's cloudfront.net name)
  --profile   the AWS CLI profile (default: $LADA_AWS_PROFILE, else lada-deploy)
"""
import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import time
import urllib.error
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DOCS = os.path.join(ROOT, "docs")
STACK, REGION = "lada-analytics-site", "us-east-2"
SKIP = ("CNAME", ".nojekyll")                 # GitHub Pages' own files
IGNORE = os.path.join(ROOT, "infra", "deploy-ignore.txt")
TYPED = (("*.html", "text/html; charset=utf-8"), ("*.json", "application/json; charset=utf-8"))
LINE = re.compile(r"^(?:\(dryrun\) )?(upload|delete): .*?s3://[^/]+/(.+?)\s*$")


def _aws_exe():
    return shutil.which("aws") or r"C:\Program Files\Amazon\AWSCLIV2\aws.exe"


def aws(profile, *args):
    """The AWS CLI's output for these arguments; its error text and a non-zero exit end the deploy."""
    r = subprocess.run([_aws_exe(), *args, "--profile", profile, "--region", REGION], capture_output=True, text=True,
                       errors="replace")
    if r.returncode:
        sys.exit(f"aws {' '.join(args[:2])} failed ({r.returncode}):\n{(r.stderr or r.stdout).strip()[-1500:]}")
    return r.stdout


def stack_outputs(profile):
    out = json.loads(aws(profile, "cloudformation", "describe-stacks", "--stack-name", STACK,
                         "--query", "Stacks[0].Outputs", "--output", "json"))
    return {o["OutputKey"]: o["OutputValue"] for o in out}


def ignored():
    """The patterns of infra/deploy-ignore.txt."""
    if not os.path.exists(IGNORE):
        return []
    return [l.strip() for l in open(IGNORE, encoding="utf-8") if l.strip() and not l.lstrip().startswith("#")]


def sync(profile, bucket, dry, delete):
    """The keys uploaded and the keys removed, from three `s3 sync` passes: clips and the rest, feed files, pages. The
    pages go last, so an upload that breaks off leaves no page live whose clips aren't; with --delete the same three
    again, once every page that is live is a new one.
    The ignore patterns come last in each pass: the CLI lets a later filter win, and with --delete a file a filter
    excludes is left alone in the bucket too."""
    passes = [(["--exclude", "*", "--include", pat, "--content-type", ctype]) for pat, ctype in TYPED]
    rest = [x for pat, _ in TYPED for x in ("--exclude", pat)] + [x for name in SKIP for x in ("--exclude", name)]
    skip = [x for pat in ignored() for x in ("--exclude", pat)]
    up, gone = [], []
    for remove in (False, True) if delete else (False,):
        for extra in [rest] + passes[::-1]:
            args = ["s3", "sync", DOCS, f"s3://{bucket}/", "--no-progress", *extra, *skip]
            args += ["--dryrun"] if dry else []
            args += ["--delete"] if remove else []
            for line in aws(profile, *args).splitlines():
                m = LINE.match(line.strip())
                if m and m.group(1) == "upload" and m.group(2) not in up:   # a dry run lists them both times
                    up.append(m.group(2))
                elif m and m.group(1) != "upload":
                    gone.append(m.group(2))
    return up, gone


def local_file(path):
    p = path.lstrip("/")
    return os.path.join(DOCS, *(p + "index.html" if p.endswith("/") or not p else p).split("/"))


def check(host, path, tries=12):
    """Whether https://host/path answers 200 with the local file's bytes; waits out an invalidation still spreading."""
    url = f"https://{host}/{path.lstrip('/')}"
    want = hashlib.sha256(open(local_file(path), "rb").read()).hexdigest()
    why = ""
    for i in range(tries):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "lada-analytics-deploy", "Cache-Control": "no-cache"})
            with urllib.request.urlopen(req, timeout=30) as r:
                if hashlib.sha256(r.read()).hexdigest() == want:
                    print(f"  live: {url}")
                    return True
                why = "an older copy is still served"
        except urllib.error.HTTPError as e:
            why = f"HTTP {e.code}"
        except OSError as e:
            why = str(e)
        time.sleep(10)
    print(f"  NOT live: {url} ({why})")
    return False


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--delete", action="store_true")
    ap.add_argument("--check", nargs="*", metavar="PATH")
    ap.add_argument("--host")
    ap.add_argument("--profile", default=os.environ.get("LADA_AWS_PROFILE", "lada-deploy"))
    a = ap.parse_args()
    if not os.path.isfile(os.path.join(DOCS, "index.html")):
        sys.exit(f"{DOCS} has no index.html: build the site first")
    out = stack_outputs(a.profile)
    up, gone = sync(a.profile, out["BucketName"], a.dry_run, a.delete)
    word = "would be " if a.dry_run else ""
    print(f"{len(up)} file(s) {word}uploaded, {len(gone)} {word}removed")
    for k in (up + [f"(removed) {k}" for k in gone])[:40]:
        print(f"  {k}")
    if len(up) + len(gone) > 40:
        print(f"  ... and {len(up) + len(gone) - 40} more")
    if a.dry_run:
        return
    # with nothing to upload too: the files may have gone up in a run whose refresh then failed, and the API's cached
    # answers go with it after a load that changed no page ("/*" counts as one path of the 1,000 free a month)
    inv = json.loads(aws(a.profile, "cloudfront", "create-invalidation", "--distribution-id", out["DistributionId"],
                         "--paths", "/*", "--output", "json"))["Invalidation"]["Id"]
    print("refreshing CloudFront ...")
    aws(a.profile, "cloudfront", "wait", "invalidation-completed", "--distribution-id", out["DistributionId"],
        "--id", inv)
    paths = a.check
    if not paths:
        pages = [k for k in up if k.endswith("index.html")]
        pages.sort(key=lambda k: ("/games/" not in k, k))
        paths = [""] + [k[:-len("index.html")] for k in pages if k != "index.html"][:5]
    host = a.host or out["DistributionDomainName"]
    ok = [check(host, p) for p in paths]
    if not all(ok):
        sys.exit("deploy uploaded, but not every page checked is live")
    print("deployed")


if __name__ == "__main__":
    main()
