from pathlib import Path
import argparse
import base64
import json
import string
import requests
import urllib3

# Disable SSL warnings, because Apple's SSL is broken
urllib3.disable_warnings()

session = requests.session()

previously_checked = set()

asset_audiences = json.load(Path("tasks/audiences.json").open(encoding="utf-8"))

asset_audiences_overrides = {
    'iPadOS': 'iOS'
}

def call_pallas(board_id, os_build, os_str, target_audience, device_identifier, product_version, counter=5):
    found_prerequisites = set()
    asset_type = 'SoftwareUpdate'
    if os_str == 'macOS':
        asset_type = 'Mac' + asset_type

    request = {
        "ClientVersion": 2,
        "CertIssuanceDay": "2025-12-08",
        "AssetType": f"com.apple.MobileAsset.{asset_type}",
        "AssetAudience": target_audience,
        "ProductType": device_identifier,
        "ProductVersion": product_version,
        "HWModelStr": board_id,
        "BuildVersion": os_build
    }
    if args.time_delay > 0:
        request['DelayPeriod'] = args.time_delay
        request['DelayRequested'] = True
        request['Supervised'] = True
    # print(json.dumps(request))

    response = session.post("https://gdmf.apple.com/v2/assets", json=request, headers={"Content-Type": "application/json"}, verify=False)

    try:
        response.raise_for_status()
    except requests.HTTPError:
        if counter == 0:
            print(request)
            raise
        return call_pallas(board_id, os_build, os_str, target_audience, device_identifier, product_version, counter - 1)

    parsed_response = json.loads(base64.b64decode(response.text.split('.')[1] + '==', validate=False))
    for asset in parsed_response['Assets']:
        if args.only_deltas and not asset.get('PrerequisiteBuild'):
            # found_prerequisites.add(f"{asset['OSVersion']} ({asset['Build']})")
            continue
        found_prerequisites.add(f"{asset['PrerequisiteOSVersion']} ({asset['PrerequisiteBuild']})")
    for item in sorted(found_prerequisites):
        print(item)

choice_list = list(asset_audiences.keys())
choice_list.extend(list(asset_audiences_overrides.keys()))

audience_choice_list = ['alternate', 'developer', 'appleseed', 'public', 'release']

parser = argparse.ArgumentParser()
parser.add_argument('-a', '--audiences', nargs="+", choices=audience_choice_list, default=audience_choice_list)
parser.add_argument('-b', '--boards', nargs="+", required=True)
parser.add_argument('-d', '--only-deltas', action='store_false')
parser.add_argument('-f', '--forks', nargs="+", type=int, required=True)
parser.add_argument('-i', '--identifiers', nargs="+", required=True)
parser.add_argument('-o', '--os', choices=choice_list, required=True)
parser.add_argument('-p', '--build-prefix', required=True)
parser.add_argument('-r', '--range', nargs='+', type=int, required=True)
parser.add_argument('-s', '--suffix-range', nargs='+', type=str)
parser.add_argument('-t', '--time-delay', type=int, default=0, choices=range(0,91))
parser.add_argument('-v', '--versions', nargs='+', required=True)
args = parser.parse_args()
if len(args.range) != 2:
    raise argparse.ArgumentTypeError("Must be exactly two values for range")
# if 5 in args.forks and len(args.suffix_range) != 2:
#     raise argparse.ArgumentTypeError("Must be exactly two values for suffix range")
if len(args.boards) != len(args.identifiers):
    raise argparse.ArgumentTypeError("Same number of boards and identifiers must be passed in")

board_identifier_map = dict(zip(args.boards, args.identifiers))

for fork in args.forks:
    suffix_range = ['']
    if fork == 0:
        start_range = args.range[0]
        end_range = args.range[1]
    else:
        start_range = int(f"{fork}{args.range[0]:03d}")
        end_range = int(f"{fork}{args.range[1]:03d}")
        if fork == 5:
            suffix_range = sorted([x for x in string.ascii_letters if x >= args.suffix_range[0] and x<= args.suffix_range[1]])

    target_audiences = []
    filtered_audiences = set()
    audience_labels = {}
    asset_audience_list = asset_audiences[asset_audiences_overrides.get(args.os, args.os)]
    for label, audience in asset_audience_list.items():
        if label not in args.audiences: continue
        if not audience: continue
        if isinstance(audience, str):
            audience_labels[audience] = label
            target_audiences.append(audience)
        else:
            for (version, audience_item) in audience.items():
                if not audience_item: continue
                if version.isnumeric() and int(args.versions[0].split(".", 1)[0]) > int(version.split(".", 1)[0]): continue
                audience_labels[audience_item] = f"{label}-{version}"
                target_audiences.append(audience_item)

    for asset_audience in target_audiences:
        audience_label = audience_labels[asset_audience]
        if suffix_range[0] != '' and audience_label.endswith('release'): continue
        print(audience_label)
        for board, identifier in board_identifier_map.items():
            for build in range(start_range, end_range+1):
                for suffix in suffix_range:
                    for version in args.versions:
                        if not audience_label.endswith('release'):
                            label_version = int(audience_label.split("-")[-1])
                            if int(version.split(".", 1)[0]) > label_version: continue
                        call_pallas(board, f"{args.build_prefix}{build}{suffix}", args.os, asset_audience, identifier, version)