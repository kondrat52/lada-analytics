"""Deploy the analytics API: package api/'s code and create or update the stack of infra/api.yml.

    deploy_api.py [--profile NAME] [--site]

Needs an administrator's sign-in (`aws login --profile lada-admin`), not the PC's upload key: it creates the table,
the function, its role and the HTTP API. Only the files the function runs go into the package (app.py, auth.py,
store.py, openapi.json), copied to build/api, which `aws cloudformation package` zips and puts in the artifacts
bucket of the site's stack. `--site` then updates the site's stack with the API's address, so the distribution
serves /api/ from it (once, or after the API has been replaced); the site's other parameters stay as they are.
"""
import argparse
import json
import os
import pathlib
import shutil
import subprocess
import sys
import tempfile

ROOT = pathlib.Path(__file__).resolve().parent.parent
REGION, SITE_STACK, API_STACK = "us-east-2", "lada-analytics-site", "lada-analytics-api"
CODE = ["app.py", "auth.py", "store.py", "openapi.json"]


def aws_exe():
    exe = shutil.which("aws") or r"C:\Program Files\Amazon\AWSCLIV2\aws.exe"
    if not os.path.exists(exe):
        sys.exit("the AWS CLI isn't installed (winget install Amazon.AWSCLI)")
    return exe


def aws(profile, *args, capture=False):
    cmd = [aws_exe(), *args, "--profile", profile, "--region", REGION]
    r = subprocess.run(cmd, capture_output=capture, text=True)
    if r.returncode:
        sys.exit((r.stderr or "").strip() or f"aws {args[0]} {args[1]} failed")
    return r.stdout if capture else None


def outputs(profile, stack):
    out = aws(profile, "cloudformation", "describe-stacks", "--stack-name", stack, "--query",
              "Stacks[0].Outputs", "--output", "json", capture=True)
    return {o["OutputKey"]: o["OutputValue"] for o in json.loads(out)}


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--profile", default="lada-admin")
    ap.add_argument("--site", action="store_true", help="also point the site's distribution at the API")
    a = ap.parse_args()

    build = ROOT / "build" / "api"
    shutil.rmtree(build, ignore_errors=True)
    build.mkdir(parents=True)
    for name in CODE:
        shutil.copy2(ROOT / "api" / name, build / name)

    site = outputs(a.profile, SITE_STACK)
    with tempfile.TemporaryDirectory() as tmp:
        packaged = os.path.join(tmp, "api.packaged.yml")
        aws(a.profile, "cloudformation", "package", "--template-file", str(ROOT / "infra" / "api.yml"),
            "--s3-bucket", site["ArtifactsBucketName"], "--s3-prefix", "api", "--output-template-file", packaged,
            capture=True)
        aws(a.profile, "cloudformation", "deploy", "--template-file", packaged, "--stack-name", API_STACK,
            "--capabilities", "CAPABILITY_NAMED_IAM", "--no-fail-on-empty-changeset",
            "--parameter-overrides", f"DeployUserName={site['DeployUserName']}")
    api = outputs(a.profile, API_STACK)
    print(f"api: table {api['TableName']}, function {api['FunctionName']}, https://{api['ApiOrigin']}/api/v1/teams")

    if a.site:
        aws(a.profile, "cloudformation", "deploy", "--template-file", str(ROOT / "infra" / "site.yml"),
            "--stack-name", SITE_STACK, "--capabilities", "CAPABILITY_NAMED_IAM", "--no-fail-on-empty-changeset",
            "--parameter-overrides", f"ApiOrigin={api['ApiOrigin']}")
        print(f"site: https://{site['DistributionDomainName']}/api/v1/teams")


if __name__ == "__main__":
    main()
