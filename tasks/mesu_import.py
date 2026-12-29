#!/usr/bin/env python3

import json
import plistlib
import random
import re
from pathlib import Path
from datetime import datetime, timezone
import string
import zoneinfo
import argparse

import remotezip
import requests

from sort_os_files import sort_os_file
from update_links import update_links

SESSION = requests.session()

parser = argparse.ArgumentParser()
parser.add_argument('-a', '--all-links', action='store_true')
args = parser.parse_args()

print(datetime.now())

beta_asset_subfolders = {
    'AirPods': {
        'AirPods2020AppleSeed': [
            'A2084'
        ],
        'AirPods2021Seed': [
            'A2084'
        ],
        'AirPods2022Seed': [
            'A2032',
            'A2084',
            'A2096',
            'A2564',
            'A2618',
            'A2968',
            'A3048',
            'A3053',
            'A3056'
        ],
        'AirPodsDeveloperSeed': [
            'A2618',
            'A2968',
            'A3048',
            'A3053',
            'A3056',
            'A3064',
            'A3122',
            'A3440',
            'A3454',
            'A3532'
        ],
        'AirPodsPublicSeed': [
            'A2618',
            'A2968',
            'A3048',
            'A3053',
            'A3056',
            'A3064',
            'A3122',
            'A3440',
            'A3454',
            'A3532'
        ]
    }
}

asset_types = {
    'AirPods': {
        'A2032': 'com_apple_MobileAsset_MobileAccessoryUpdate_A2032_EA',
        'A2084': 'com_apple_MobileAsset_MobileAccessoryUpdate_A2084_EA',
        'A2096': 'com_apple_MobileAsset_MobileAccessoryUpdate_A2096_EA',
        'A2564': 'com_apple_MobileAsset_MobileAccessoryUpdate_A2564_EA',
        'A2618': 'com_apple_MobileAsset_UARP_A2618',
        'A2968': 'com_apple_MobileAsset_UARP_A2968',
        'A3048': 'com_apple_MobileAsset_UARP_A3048',
        'A3053': 'com_apple_MobileAsset_UARP_A3053',
        'A3056': 'com_apple_MobileAsset_UARP_A3056',
        'A3064': 'com_apple_MobileAsset_UARP_A3064',
        'A3122': 'com_apple_MobileAsset_UARP_A3122',
        'A3454': 'com_apple_MobileAsset_UARP_A3454',
        'A3440': 'com_apple_MobileAsset_UARP_A3440',
        'A3532': 'com_apple_MobileAsset_UARP_A3532',
        'A3184': [
            'com_apple_MobileAsset_MobileAccessoryUpdate_A3184_EA',
            'com_apple_MobileAsset_MobileAccessoryUpdate_A3184-24E_EA'
        ]
    },
    'AirTags': {
        'A2187': 'com_apple_MobileAsset_MobileAccessoryUpdate_DurianFirmware'
    },
    'Beats': {
        'A2048': 'com_apple_MobileAsset_MobileAccessoryUpdate_A2048_EA',
        'A2577': 'com_apple_MobileAsset_MobileAccessoryUpdate_A2577_EA',
        'A3476': [
            'com_apple_MobileAsset_MobileAccessoryUpdate_A3476_EA',
            'com_apple_MobileAsset_UARP_A3476'
        ],
        'A3157': 'com_apple_MobileAsset_UARP_A3157'
    },
    'Keyboards': {
        'A2520': 'com_apple_MobileAsset_MobileAccessoryUpdate_KeyboardFirmware_10',
        'A2450': 'com_apple_MobileAsset_MobileAccessoryUpdate_KeyboardFirmware_8',
        'A2449': 'com_apple_MobileAsset_MobileAccessoryUpdate_KeyboardFirmware_6',
        'A1644': 'com_apple_MobileAsset_MobileAccessoryUpdate_KeyboardFirmware_5',
        'A1843': 'com_apple_MobileAsset_MobileAccessoryUpdate_ExternalKeyboardFirmware',
    },
    'Keyboard Covers': {
        'A2974': 'com_apple_MobileAsset_UARP_A2974',
        'A2975': 'com_apple_MobileAsset_UARP_A2975',
        'A3339': 'com_apple_MobileAsset_UARP_A3339',
        'A3340': 'com_apple_MobileAsset_UARP_A3340',
    }
}

os_str_map = {
    'AirPods': 'Bluetooth Headset Firmware',
    'AirTags': 'Durian Firmware',
    'Beats': 'Bluetooth Headset Firmware',
    'Keyboards': 'Keyboard Firmware',
    'Keyboard Covers': 'Keyboard Firmware',
}

os_subfolder_map = {
    'AirPods': ['', 'macos'],
    'AirTags': [''],
    'Beats': ['', 'macos'],
    'Keyboards': ['', 'macos'],
    'Keyboard Covers': [''],
}

os_asset_type_maps = {
    'AirPods': ['', 'AirPods2020AppleSeed', 'AirPods2021Seed', 'AirPods2022Seed', 'AirPodsDeveloperSeed', 'AirPodsPublicSeed'],
    'AirTags': [''],
    'Beats': [''],
    'Keyboards': [''],
    'Keyboard Covers': [''],
}

release_notes_map = {
    'AirPods': 'https://support.apple.com/106340',
    'AirTags': 'https://support.apple.com/102183'
}

device_map = {
    'A1644': [
        'Magic Keyboard (1st generation)'
    ],
    'A1843': [
        'Magic Keyboard with Numeric Keypad'
    ],
    'A2032': [
        "AirPods1,2-left",
        "AirPods1,2-right"
    ],
    'A2048': [
        "PowerbeatsPro1,1-left",
        "PowerbeatsPro1,1-right",
        "PowerbeatsPro2,1-left",
        "PowerbeatsPro2,1-right",
        "PowerbeatsPro2,1-left",
        "PowerbeatsPro2,1-right"
    ],
    'A2084': [
        "AirPodsPro1,1-left",
        "AirPodsPro1,1-right"
    ],
    'A2096': [
        "AirPodsMax1,1"
    ],
    'A2187': [
        "AirTag1,1"
    ],
    'A2449': [
        'Magic Keyboard with Touch ID'
    ],
    'A2450': [
        'Magic Keyboard (2nd generation)'
    ],
    'A2520': [
        'Magic Keyboard with Touch ID and Numeric Keypad'
    ],
    'A2564': [
        "AirPods1,3-left",
        "AirPods1,3-right"
    ],
    'A2577': [
        "BeatsFitPro1,1-left",
        "BeatsFitPro1,1-right"
    ],
    'A2618': [
        "AirPodsPro1,2-left",
        "AirPodsPro1,2-right"
    ],
    'A2968': [
        "AirPodsPro1,2-usbc-case"
    ],
    'A2974': [
        'Magic Keyboard for iPad Pro 13-inch (M4)'
    ],
    'A2975': [
        'Magic Keyboard for iPad Pro 11-inch (M4)'
    ],
    'A3048': [
        "AirPodsPro1,2-usbc-left",
        "AirPodsPro1,2-usbc-right"
    ],
    'A3053': [
        'AirPods1,4-left',
        'AirPods1,4-right'
    ],
    'A3056': [
        'AirPods1,5-left',
        'AirPods1,5-right'
    ],
    'A3064': [
        'AirPodsPro1,3-left',
        'AirPodsPro1,3-right'
    ],
    'A3122': [
        'AirPodsPro1,3-case'
    ],
    'A3157': [
        'Powerb3,1-left',
        'Powerb3,1-right'
    ],
    'A3184': [
        "AirPodsMax1,1-usbc"
    ],
    'A3339': [
        'Magic Keyboard for iPad Air 11-inch (M3)'
    ],
    'A3340': [
        'Magic Keyboard for iPad Air 13-inch (M3)'
    ],
    'A3454': [
        "AirPodsMax1,2"
    ],
    'A3476': [
        "Powerbeats Fit-left",
        "Powerbeats Fit-right"
    ],
    'A3440': [
        'AirPods3,8-left',
        'AirPods3,8-right'
    ],
    'A3532': [
        'AirPods3,7-left',
        'AirPods3,7-right'
    ]
}

def call_mesu(url):
    files = set()
    asset_response = SESSION.get(f"{url}?{"".join(random.choices(string.ascii_letters, k=5))}cachebust{random.randint(100, 1000)}")
    try:
        asset_response.raise_for_status()
    except requests.HTTPError as ex:
        if ex.response.status_code != 403:
            raise ex
        print(f"Skipping {url.split("/assets/", 1)[1].rsplit("/", 1)[0]}")
        return files
    asset_plist = plistlib.loads(asset_response.content)
    release_date = datetime.strptime(asset_response.headers.get("Last-Modified").replace(" GMT", ""), '%a, %d %b %Y %H:%M:%S').replace(tzinfo=timezone.utc).astimezone(zoneinfo.ZoneInfo('America/Los_Angeles')).strftime("%Y-%m-%d")
    for asset in asset_plist['Assets']:
        kern_version = re.search(r"\d+(?=[a-zA-Z])", asset['Build']).group()
        file_path = f"osFiles/{os_str_map[asset_type]}/{kern_version}x/{asset['Build']}.json"

        if not Path(file_path).exists():
            Path(file_path).parent.mkdir(exist_ok=True)
            with remotezip.RemoteZip(f"{asset['__BaseURL']}{asset['__RelativePath']}") as file:
                manifest_paths = [f for f in file.namelist() if f.endswith("BuildManifest.plist")]
                buildtrain = None
                version = None
                if manifest_paths:
                    build_manifest = plistlib.loads(file.read(manifest_paths[0]))
                    buildtrain = build_manifest['BuildIdentities'][0]['Info']['BuildTrain']
                    version = build_manifest['ProductVersion']
                if os_str_map[asset_type] == 'Bluetooth Headset Firmware' and not version:
                    if asset['FirmwareVersionMinor'] > 1000:
                        version = '.'.join(str(asset['FirmwareVersionMajor']))
                    else:
                        version = f"{asset['FirmwareVersionMajor']}.{asset['FirmwareVersionMinor']}"
                elif os_str_map[asset_type] == 'Durian Firmware':
                    version = f"{asset['FirmwareVersionMajor']}.{asset['FirmwareVersionMinor']}.{asset['FirmwareVersionRelease']}"
                print(f"\tNo file found for build {asset['Build']}, creating new file")
                print(f"\tCurrent version is: {version}")
                friendly_version = input("\tEnter version (include beta/RC), or press Enter to keep current: ").strip() or version
                base_contents = {
                    "osStr": os_str_map[asset_type],
                    "version": friendly_version,
                    "build": asset['Build'],
                    "released": release_date,
                    "deviceMap": []
                }
                if buildtrain:
                    base_contents['buildTrain'] = buildtrain

                if 'Seed/' in url:
                    base_contents["beta"] = True
                elif release_notes_map.get(asset_type):
                    base_contents["releaseNotes"] = release_notes_map[asset_type]
                with Path(file_path).open("w", encoding="utf-8", newline="\n") as open_file:
                    json.dump(base_contents, open_file, indent=4, ensure_ascii=False)

        with Path(file_path).open(encoding="utf-8") as open_file:
            file_data = json.load(open_file)
        if device_map[model][0] in file_data['deviceMap']:
            continue
        source = {"deviceMap": device_map[model], "type": "ota", "links": [{"url": f"{asset['__BaseURL']}{asset['__RelativePath']}", "active": True}]}
        print(f"New build {asset['Build']} for {model}")
        if release_date != file_data['released']:
            extended_items = []
            extended_item_processed = False
            extended_item_changed = False
            for item in file_data.get('createDuplicateEntries', []):
                if item.get('released', file_data['released']) == release_date:
                    extended_item_processed = True
                    if device_map[model][0] not in item['deviceMap']:
                        item['deviceMap'].extend(device_map[model])
                        item.setdefault('sources', []).append(source)
                        extended_item_changed = True
                extended_items.append(item)
            
            if not extended_item_processed:
                extended_items.append({
                    'uniqueBuild': f"{file_data['build']}-{model}",
                    'released': release_date,
                    'deviceMap': device_map[model],
                    'sources': [source]
                })
                extended_item_changed = True
            if not extended_item_changed:
                continue
            file_data['createDuplicateEntries'] = extended_items
        else:
            file_data['deviceMap'].extend(device_map[model])
            file_data.setdefault('sources', []).append(source)

        with Path(file_path).open("w", encoding="utf-8", newline="\n") as open_file:
            json.dump(sort_os_file(None, file_data), open_file, indent=4, ensure_ascii=False)

        files.add(Path(file_path))
    return files

processed_files = set()
for asset_type, assets in asset_types.items():
    for subfolder in os_subfolder_map[asset_type]:
        subfolder_url = f"{subfolder}/" if subfolder else ""
        for sub_asset_type in os_asset_type_maps[asset_type]:
            sub_asset_type_url = f"{sub_asset_type}/" if sub_asset_type else ""
            for model, asset_link in assets.items():
                if isinstance(asset_link, list):
                    for asset_sublink in asset_link:
                        skip = False
                        if sub_asset_type:
                            filtered_models = beta_asset_subfolders[asset_type][sub_asset_type]
                            skip_filtering = args.all_links and '202' not in sub_asset_type
                            if filtered_models and not skip_filtering and model not in filtered_models:
                                skip = True
                            if '202' in sub_asset_type and subfolder:
                                skip = True
                        if not skip:
                            processed_files.update(call_mesu(f'https://mesu.apple.com/assets/{subfolder_url}{sub_asset_type_url}{asset_sublink}/{asset_sublink}.xml'))
                else:
                    skip = False
                    if sub_asset_type:
                        filtered_models = beta_asset_subfolders[asset_type][sub_asset_type]
                        skip_filtering = args.all_links and '202' not in sub_asset_type
                        if filtered_models and not skip_filtering and model not in filtered_models:
                            skip = True
                        if '202' in sub_asset_type and subfolder:
                            skip = True
                    if not skip:
                        processed_files.update(call_mesu(f'https://mesu.apple.com/assets/{subfolder_url}{sub_asset_type_url}{asset_link}/{asset_link}.xml'))

if processed_files:
    update_links(list(processed_files))
