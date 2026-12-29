#!/usr/bin/env python3

import json
import plistlib
import random
from pathlib import Path
import string
from zoneinfo import ZoneInfo
import argparse
from datetime import date

import requests

from file_downloader import handle_pkg_file
from sort_os_files import sort_os_file
from update_links import update_links

parser = argparse.ArgumentParser()
parser.add_argument('-v', '--version', type=int, default=27)
parser.add_argument('-b', '--beta', action='store_true')
parser.add_argument('-a', '--all', action='store_true')
args = parser.parse_args()

if args.version in range(19, 26):
    parser.error("Version cannot be between 19 and 25")

SESSION = requests.session()

LEGACY_OFFSET = 1
if args.version == 26:
    OFFSET_VERSION = 11
elif args.version < 26:
    OFFSET_VERSION = 4
else:
    if args.version == 27:
        LEGACY_OFFSET = 11
    OFFSET_VERSION = 1

mac_versions = [
    args.version - OFFSET_VERSION - LEGACY_OFFSET,
    args.version - OFFSET_VERSION
]

with Path("tasks/macos_codenames.json").open(encoding="utf-8") as opened_codenames_file:
    mac_codenames = json.load(opened_codenames_file)

MAC_CATALOG_SUFFIX = ''
if args.beta:
    MAC_CATALOG_SUFFIX = 'seed'

SAFARI_DETAILS = {}

for mac_version in mac_versions:
    raw_sucatalog = SESSION.get(f'https://swscan.apple.com/content/catalogs/others/index-{mac_version}{MAC_CATALOG_SUFFIX}-1.sucatalog?{"".join(random.choices(string.ascii_letters, k=5))}cbust{random.randint(100, 1000)}')
    raw_sucatalog.raise_for_status()

    plist = plistlib.loads(raw_sucatalog.content).get('Products', {})
    catalog_safari = None
    for product in plist.values():
        if f"Safari{args.version}" not in product.get("ServerMetadataURL", "") or mac_codenames[str(mac_version)] not in product.get("ServerMetadataURL", ""):
            continue
        if product['PostDate'].date() != date.today() and not args.all:
            continue

        dist_response = SESSION.get(product['Distributions']['English']).text
        dist_version = dist_response.split('"SU_VERS" = "')[1].split('"')[0].replace('Seed', 'beta')
        catalog_safari = product
        break

    if not catalog_safari:
        print(f'Missing Safari for macOS {mac_version}')
        continue

    manifest_path = 'Library/Apple/Safari/Cryptex/Restore/BuildManifest.plist'
    url = catalog_safari['Packages'][0]['URL'].replace("http://", "https://")
    (file_hashes, manifest) = handle_pkg_file(download_link=url, hashes=['md5', 'sha1', 'sha2-256'], extracted_manifest_file_path=manifest_path, file_suffix=f"-safari-{mac_version}")

    safari_build = manifest['ProductBuildVersion']
    supported_devices = ["Safari (macOS)"]
    safari_buildtrain = manifest['BuildIdentities'][0]['Info']['BuildTrain']

    is_beta = 'beta' in dist_version
    if not SAFARI_DETAILS.get(safari_build):
        release_notes_link = ''
        if not is_beta and len(dist_version.split('.')) <= 2:
            release_notes_link = f'https://developer.apple.com/documentation/safari-release-notes/safari-{dist_version.removesuffix(".0").replace(".", "_")}-release-notes'

        SAFARI_DETAILS[safari_build] = {
            "osStr": "Safari",
            "version": dist_version,
            "build": safari_build,
            "released": catalog_safari['PostDate'].replace(tzinfo=ZoneInfo('UTC')).astimezone(ZoneInfo('America/Los_Angeles')).strftime("%Y-%m-%d"),
            "deviceMap": supported_devices,
            "osMap": [],
            "sources": []
        }

        if release_notes_link:
            SAFARI_DETAILS[safari_build]['releaseNotes'] = release_notes_link

        if is_beta:
            SAFARI_DETAILS[safari_build]['beta'] = True


    SAFARI_DETAILS[safari_build]["osMap"].append(f"macOS {mac_version}")

    if SAFARI_DETAILS[safari_build].get('buildTrain'):
        if not isinstance(SAFARI_DETAILS[safari_build]['buildTrain'], list):
            SAFARI_DETAILS[safari_build]['buildTrain'] = [SAFARI_DETAILS[safari_build]['buildTrain']]
        SAFARI_DETAILS[safari_build]['buildTrain'] = set(SAFARI_DETAILS[safari_build]['buildTrain'])
        SAFARI_DETAILS[safari_build]['buildTrain'].add(safari_buildtrain)
        SAFARI_DETAILS[safari_build]['buildTrain'] = list(SAFARI_DETAILS[safari_build]['buildTrain'])
    else:
        SAFARI_DETAILS[safari_build]['buildTrain'] = safari_buildtrain

    SAFARI_DETAILS[safari_build]["sources"].append({
        "type": "pkg",
        "deviceMap": supported_devices,
        "osMap": [
            f"macOS {mac_version}"
        ],
        "hashes": file_hashes,
        "links": [
            {
                "url": url
            }
        ]
    })

for build, details in SAFARI_DETAILS.items():
    safari_file = Path(f'osFiles/Software/Safari/{args.version}.x/{build}.json')
    if not safari_file.parent.exists():
        safari_file.parent.mkdir()
    if safari_file.exists():
        with safari_file.open(encoding="utf-8") as opened_safari_file:
            parsed_safari_file = json.load(opened_safari_file)
        if parsed_safari_file['version'] != details['version'] or parsed_safari_file['osMap'] != details['osMap']:
            if parsed_safari_file.get('beta') and not details.get('beta'):
                build_suffix = parsed_safari_file['version'].split(" ", 1)[1].replace(" ", "")
                parsed_safari_file['uniqueBuild'] = f"{build}-{build_suffix}"
                old_safari_file = Path(f"osFiles/Software/Safari/{args.version}.x/{build}-{build_suffix}.json")
                with old_safari_file.open("w", encoding="utf-8", newline="\n") as opened_old_safari_file:
                    json.dump(sort_os_file(None, parsed_safari_file), opened_old_safari_file, indent=4, ensure_ascii=False)
            else:
                if details.get('beta'):
                    build_suffix = details['version'].split(" ", 1)[1].replace(" ", "")
                else:
                    build_suffix = mac_codenames[details['osMap'][0].split(" ", 1)[1]].replace(" ", "").lower()
                safari_file = Path(f"osFiles/Software/Safari/{args.version}.x/{build}-{build_suffix}.json")
                details['uniqueBuild'] = f"{build}-{build_suffix}"
                if safari_file.exists():
                    print(f"Skipping {build} for {', '.join(details['osMap'])}")
                    continue
        else:
            print(f"Skipping {build} for {', '.join(details['osMap'])}")
            continue
    with safari_file.open("w", encoding="utf-8", newline="\n") as opened_safari_file:
        json.dump(sort_os_file(None, details), opened_safari_file, indent=4, ensure_ascii=False)
    update_links([safari_file])
