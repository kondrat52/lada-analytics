"""The DNS zone of analytics.ladaseattle.com in Route 53: what is in it, and the few changes it ever needs.

  dns.py show                        the zone's records, and whether ladaseattle.com delegates the name to it yet
  dns.py serve pages|cloudfront      point the name at GitHub Pages' addresses, or at the site's distribution
  dns.py validation NAME VALUE       the CNAME record ACM asks for to prove the name is ours
                                     (aws acm describe-certificate: ResourceRecord.Name and .Value)

ladaseattle.com is hosted elsewhere and isn't ours to edit. Its owner delegates this one name to the zone's four name
servers, once (asked on Dec 15, 2026), and every record under it is then ours. The zone was made by hand, `aws route53
create-hosted-zone`, and is not in a CloudFormation stack: with the owner's `aws login` session CloudFormation's calls
to Route 53 fail ("The security token included in the request is invalid"), while the CLI's own work. Never delete
the zone: a new one gets four other name servers, and the domain's owner has to be asked again.

Every change needs the owner's sign-in (profile lada-admin); `serve cloudfront` is the switch of the site to AWS and
is run only on the owner's word that day, after the distribution carries the name and an issued certificate.
"""
import json
import subprocess
import sys
import tempfile

from deploy import _aws_exe, stack_outputs

NAME = "analytics.ladaseattle.com."
PARENT_NS = ("ns1.mysecurecloudhost.com", "ns2.mysecurecloudhost.com", "ns3.mysecurecloudhost.com", "ns4.mysecurecloudhost.com")
# GitHub Pages by address (docs.github.com, "Managing a custom domain"): a zone's apex can't be a CNAME.
PAGES_A = ("185.199.108.153", "185.199.109.153", "185.199.110.153", "185.199.111.153")
PAGES_AAAA = ("2606:50c0:8000::153", "2606:50c0:8001::153", "2606:50c0:8002::153", "2606:50c0:8003::153")
# Who may issue a certificate for the name. While it was a CNAME to github.io, GitHub's own CAA applied and Amazon was
# refused (ACM's CAA_ERROR of Dec 14, 2026). Amazon for CloudFront's; Let's Encrypt for the one GitHub Pages renews.
CAA = ('0 issue "amazon.com"', '0 issue "letsencrypt.org"')
CLOUDFRONT_ZONE = "Z2FDTNDATAQYW2"       # CloudFront's own zone id, the same for every distribution
TTL = 300                                # five minutes, so a change of where the name points is quick


def r53(*args, profile="lada-admin"):
    r = subprocess.run([_aws_exe(), "route53", *args, "--profile", profile, "--output", "json"], capture_output=True,
                       text=True, errors="replace")
    if r.returncode:
        sys.exit(f"aws route53 {args[0]} failed ({r.returncode}):\n{(r.stderr or r.stdout).strip()[-1200:]}")
    return json.loads(r.stdout or "null")


def zone_id():
    z = [z for z in r53("list-hosted-zones")["HostedZones"] if z["Name"] == NAME]
    if len(z) != 1:
        sys.exit(f"{len(z)} hosted zone(s) named {NAME}: expected exactly one")
    return z[0]["Id"].split("/")[-1]


def plain(name, typ, values):
    return {"Name": name, "Type": typ, "TTL": TTL, "ResourceRecords": [{"Value": v} for v in values]}


def change(zid, comment, changes):
    with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False, encoding="utf-8") as f:
        json.dump({"Comment": comment, "Changes": changes}, f)
    info = r53("change-resource-record-sets", "--hosted-zone-id", zid, "--change-batch", "file://" + f.name.replace("\\", "/"))
    print(f"{comment}: {info['ChangeInfo']['Status']} ({info['ChangeInfo']['Id'].split('/')[-1]})")


def show():
    zid = zone_id()
    ours = None
    for s in r53("list-resource-record-sets", "--hosted-zone-id", zid)["ResourceRecordSets"]:
        to = s["AliasTarget"]["DNSName"] + " (alias)" if "AliasTarget" in s else ", ".join(v["Value"] for v in s["ResourceRecords"])
        print(f"  {s['Name']:<44} {s['Type']:<5} {to}")
        if s["Type"] == "NS" and s["Name"] == NAME:
            ours = {v["Value"].rstrip(".").lower() for v in s["ResourceRecords"]}
    ok = 0
    for ns in PARENT_NS:        # what each of ladaseattle.com's own name servers says about the name
        out = subprocess.run(["nslookup", "-type=NS", NAME, ns], capture_output=True, text=True, errors="replace").stdout.lower()
        got = {w.rstrip(".") for w in out.split() if "awsdns" in w}
        ok += got == ours
        print(f"  {ns}: {'delegated to the zone' if got == ours else 'not delegated' + (f' (says {sorted(got)})' if got else '')}")
    print(f"zone {zid}: {'delegated at all four' if ok == len(PARENT_NS) else f'delegated at {ok} of {len(PARENT_NS)}'}")
    return ok == len(PARENT_NS)


def serve(where):
    zid = zone_id()
    if where == "pages":
        sets = [plain(NAME, "A", PAGES_A), plain(NAME, "AAAA", PAGES_AAAA)]
    else:
        dist = stack_outputs("lada-admin")["DistributionDomainName"]
        sets = [{"Name": NAME, "Type": t, "AliasTarget": {"DNSName": dist, "HostedZoneId": CLOUDFRONT_ZONE,
                                                           "EvaluateTargetHealth": False}} for t in ("A", "AAAA")]
    # an alias and a plain record of one name and type replace each other in a single UPSERT
    change(zid, f"{NAME} served by {where}", [{"Action": "UPSERT", "ResourceRecordSet": s} for s in sets + [plain(NAME, "CAA", CAA)]])


def validation(name, value):
    if not name.rstrip(".").endswith(NAME.rstrip(".")):
        sys.exit(f"{name} is not under {NAME}")
    change(zone_id(), "ACM's validation record", [{"Action": "UPSERT", "ResourceRecordSet": plain(name, "CNAME", [value])}])


if __name__ == "__main__":
    a = sys.argv[1:]
    if a == ["show"]:
        sys.exit(0 if show() else 1)
    elif len(a) == 2 and a[0] == "serve" and a[1] in ("pages", "cloudfront"):
        serve(a[1])
    elif len(a) == 3 and a[0] == "validation":
        validation(a[1], a[2])
    else:
        sys.exit(__doc__)
