#!/usr/bin/env python3

import json
import plistlib
from pathlib import Path
import random
import string

import packaging
import requests
from urllib.parse import unquote

from common_update_import import OS_MAP
from sort_os_files import build_number_sort, device_sort

# other links:
# http://ax.phobos.apple.com.edgesuite.net/WebObjects/MZStore.woa/wa/com.apple.jingle.appserver.client.MZITunesClientCheck/version
# https://s.mzstatic.com/version
# https://itunes.com/version (redirect to mzstatic)
# All are the same

urls = [
    "https://itunes.apple.com/WebObjects/MZStore.woa/wa/com.apple.jingle.appserver.client.MZITunesClientCheck/version",
    "https://mesu.apple.com/assets/macos/com_apple_macOSIPSW/com_apple_macOSIPSW.xml",
    "https://mesu.apple.com/assets/bridgeos/com_apple_bridgeOSIPSW/com_apple_bridgeOSIPSW.xml",
    "https://mesu.apple.com/assets/visionos/com_apple_visionOSIPSW/com_apple_visionOSIPSW.xml"
]

def get_os_str(supported_device, version):
    for product_prefix, product_os_str in OS_MAP:
        if supported_device.startswith(product_prefix):
            if product_os_str == "iPadOS" and packaging.version.parse(version) < packaging.version.parse("13.0"):
                product_os_str = "iOS"
            return product_os_str
        if product_prefix in supported_device:
            return product_os_str
    print(supported_device)

ipsw_list = {}
known_builds = [
    # iOS
    '4B1',      # 1.1.5
    '7E18',     # 3.1.3
    '8C148',    # 4.2.1
    '9B206',    # 5.1.1
    '10B500',   # 6.1.6
    '11D257',   # 7.1.2
    '13G36',    # 9.3.5
    '13G37',    # 9.3.6
    '14G60',    # 10.3.3
    '14G61',    # 10.3.4
    '16H88',    # 12.5.8
    '19H422',   # 15.8.8
    '20H392',   # 16.7.16
    '21H461',   # 17.7.11
    '22H374',   # 18.7.10
    '22H390',   # 18.7.12
    '23H131',   # 26.7.3
    '24B156',   # 27.2.1
    '24B8156',  # 27.2.1
    '24B91034', # 27.2.1
    # tvOS
    '11D258',   # 6.2.1
    '12H1006',  # 7.9
    '23L773',   # 26.6
    '23L781',   # 26.6.1
    '24K157',   # 27.2.1
    # others
    '24N124',   # visionOS 27.2.1
    '24P6005',  # bridgeOS 11.0
    '24V560',   # HomeView 27.2.2
    '26B131',   # macOS 27.2.1
    '26B7131',  # macOS 27.2.1
    '26B8132',  # macOS 27.2.1
]

filename_prefix_map = {
    'AppleTV': 'AppleTV',
    'HomePod': 'AudioAccessory',
    'HomeView': 'HomeAccessory',
    'iOS': 'iPhone',
    'iPad': 'iPad',
    'iPhone': 'iPhone',
    'iPod': 'iPod',
}
builds = set()
for url in urls:
    response = requests.get(url + f"?{random.choices(string.ascii_letters, k=15)}cachebust{random.randint(100, 1000)}", timeout=30)
    response.raise_for_status()

    plist = plistlib.loads(response.content)
    # Ignore super-old IPSWs
    version_group = plist["MobileDeviceSoftwareVersionsByVersion"][list(plist["MobileDeviceSoftwareVersionsByVersion"].keys())[-1]]
    for device, device_info in version_group["MobileDeviceSoftwareVersions"].items():
        for build, build_info in device_info.items():
            if build == "Unknown":
                if "Universal" in build_info:
                    build_info = build_info["Universal"]
            if build_info.keys() == {"SameAs"}:
                continue
            for variant in [i for i in build_info.values() if isinstance(i, dict)]:
                if variant.get('PurchasedRestore'): continue
                if not variant["FirmwareURL"]:
                    continue
                if variant["FirmwareURL"].startswith('protected'):
                    continue
                if variant.get('BuildVersion') in known_builds:
                    continue
                builds.add(variant['BuildVersion'])
                os_str = get_os_str(device, variant['ProductVersion'])
                if not ipsw_list.get(f"{os_str}-{variant['BuildVersion']}"):
                    ipsw_list[f"{os_str}-{variant['BuildVersion']}"] = {
                        "osStr": os_str,
                        "version": variant['ProductVersion'],
                        "build": variant['BuildVersion'],
                        "links": {}
                    }
                if not ipsw_list[f"{os_str}-{variant['BuildVersion']}"]["links"].get(unquote(variant["FirmwareURL"])):
                    ipsw_list[f"{os_str}-{variant['BuildVersion']}"]["links"][unquote(variant["FirmwareURL"])] = {
                        "device": set(),
                        "url": unquote(variant["FirmwareURL"]),
                        "hashes": {}
                    }
                ipsw_list[f"{os_str}-{variant['BuildVersion']}"]["links"][unquote(variant["FirmwareURL"])]["device"].add(device)
                if variant.get("FirmwareSHA1"):
                    ipsw_list[f"{os_str}-{variant['BuildVersion']}"]["links"][unquote(variant["FirmwareURL"])]["hashes"]["sha1"] = variant["FirmwareSHA1"]
                if variant.get("DocumentationURL"):
                    ipsw_list[f"{os_str}-{variant['BuildVersion']}"].setdefault('ipd', {})
                    doc_filename = variant['DocumentationURL'].split('/')[-1]
                    for prefix, ipd_property in filename_prefix_map.items():
                        if doc_filename.startswith(prefix):
                            ipsw_list[f"{os_str}-{variant['BuildVersion']}"]['ipd'][ipd_property] = variant['DocumentationURL']
                            break

print(sorted(builds, key=build_number_sort))
if bool(ipsw_list):
    cleaned_list = []
    count = 0
    for item in ipsw_list.values():
        raw_links = list(item["links"].values())
        item["links"] = []
        for link in raw_links:
            link["device"] = ", ".join(sorted(list(link["device"]), key=device_sort))
            item["links"].append(link)
        count += len(item["links"])
        cleaned_list.append(item)
    print(f"{count} links added")
    _ = [i.unlink() for i in Path.cwd().glob("import.*") if i.is_file()]
    with Path("import.json").open("w", encoding="utf-8") as open_import_file:
        json.dump(cleaned_list, open_import_file, indent=4)
