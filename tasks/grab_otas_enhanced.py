from pathlib import Path
import re
import argparse
import base64
import json
import uuid
import packaging.version
import requests
import urllib3
from pyhpke import AEADId, CipherSuite, KDFId, KEMId, KEMKey
from sort_os_files import build_number_sort, device_sort

class SetEncoder(json.JSONEncoder):
    def default(self, o):
        if isinstance(o, set):
            return list(o)
        return json.JSONEncoder.default(self, o)


# Disable SSL warnings, because Apple's SSL is broken
urllib3.disable_warnings()

session = requests.session()

AEA_PROFILE__HKDF_SHA256_AESCTR_HMAC__SYMMETRIC__NONE = 1

suite = CipherSuite.new(KEMId.DHKEM_P256_HKDF_SHA256, KDFId.HKDF_SHA256, AEADId.AES256_GCM)

added_builds = {
    '19A346': ['19A340', '19A345|19A344'],
    '19B75': ['19B74'],
    '19C57': ['19C56'],
    '20H19': ['20-20H18'],
    '21A329': ['21A326'],
    '21A327': ['21A329'],
    '21A350': ['21A340', '21A351'],
    '21B80': ['21B74'],
    '21F90': ['21-21F101', '22-21F101'],
    '21G80': ['21G79'],
    '21H433': ['21H432'],
    '22A3354': ['22A3351'],
    '22C152': ['22C154'],
    '22D63': ['22D64'],
    '22H124': ['23-22H123', '24-22H123'],
    '22H340': ['23-22H352', '23-22H355', '24-22H355'],
    '23A5297m': ['23A5297n'],
    '22G86': ['22G84', '23-22G90', '24-22G90'],
    '22H374': ['22H373'],
    '23A341': ['23A330', '23A340', '23A345'],
    '23A355': ['23A357'],
    '23A8355': ['23A8357'],
    '23B85': ['23B82'],
    '23C55': ['23C52'],
    '23D127': ['23D125'],
    '23D8133': ['23D8128'],
    '23E246': ['24-23E244'],
    '23F77': ['23F75', '23F81'],
    '23G83': ['23-23G80', '23G82'],
    '23H24': ['23-23H20'],
    '23H128': ['23H127'],
    '24A427': ['24A425'],
    '24A437': ['24A425', '24A427', '24A435'],
    '24A446': ['24A391', '24A400', '24A445'],
    '24B119': ['24B115'],
    '24C69': ['24C80']
}

ignore_builds = {
    'audioOS': ['17L256', '17L562', '17L570']
}

ignore_result_builds = {
    'iOS': ['23H131', '24A5418b'],
    'iPadOS': ['23H131', '24A5418b'],
    'macOS': ['25G83'],
    'tvOS': ['23L781'],
    'watchOS': ['16U711', '17U224', '19U526', '20U512', '21U594', '22U95', '23U101']
}

legacy_versions = {
    'iOS': [15, 16, 18],
    'iPadOS': [15, 16, 17, 18, 26],
    'tvOS': [26],
    'watchOS': [26],
}

asset_audiences_overrides = {
    'iPadOS': 'iOS'
}

kernel_marketing_version_offset_map = {
    'macOS': 9,
    'watchOS': 11,
    'visionOS': 20
}

default_kernel_marketing_version_offset = 4

with Path("tasks/audiences.json").open(encoding="utf-8") as open_audiences_file:
    asset_audiences = json.load(open_audiences_file)

asset_types = {
    'macOS': ['MacSoftwareUpdate', 'MacRecoveryOSUpdate', 'SFRSoftwareUpdate'],
    'default': ['SoftwareUpdate', 'RecoveryOSUpdate']
}

update_types = {
    'DarwinAccessoryUpdate': 'ota',
    'MacRecoveryOSUpdate': 'recovery',
    'MacSoftwareUpdate': 'ota',
    'SFRSoftwareUpdate': 'sfr',
    'RecoveryOSUpdate': 'recovery',
    'SoftwareUpdate': 'ota',
}

default_mac_devices = [
    'iMac14,4',         # Intel, only supports up to Big Sur
    'MacBookAir7,1',    # Intel, only supports up to Monterey
    'MacBookPro14,1',   # Intel, only supports up to Ventura
    'MacBookAir8,1',    # Intel, only supports up to Sonoma
    'MacBookAir9,1',    # Intel, only supports up to Sequoia
    'MacPro7,1',        # Intel, only supports up to Tahoe
    'MacBookPro17,1',   # M1, covers all released Apple Silicon builds
    'MacBookPro18,1',   # M1 Pro, covers all released Apple Silicon builds + Ventura 13.6.2
    'Mac14,2',          # Covers Monterey 12.4 (WWDC 2022) forked builds
    'Mac14,3',          # Covers Ventura 13.0 forked builds
    'Mac14,6',          # Covers Ventura 13.0 forked builds + Ventura 13.6.2
    'Mac14,15',         # Covers Ventura 13.3 (WWDC 2023) forked builds
    'Mac14,14',         # Covers Ventura 13.4 (WWDC 2023) forked builds
    'Mac15,3',          # Covers Ventura 13.5/13.6.2 forked builds
    'Mac15,6',          # Covers Sonoma 14.1 forked builds
    'Mac15,12',         # Covers Sonoma 14.3 forked builds
    'Mac16,1',          # Covers Sequoia 15.0 forked builds
    'Mac16,5',          # Covers Sequoia 15.1 forked builds
    'Mac16,12',         # Covers Sequoia 15.2 forked builds
    'Mac16,9',          # Covers Sequoia 15.3 forked builds
    'Mac17,2',          # Covers Tahoe 26.0 forked builds
    'Mac17,3',          # Covers Tahoe 26.2 forked builds
    'Mac17,5',          # Covers Tahoe 26.3.2 forked builds
    'Mac17,6',          # Covers Tahoe 26.3 forked builds
    'Mac17,10',         # Covers Golden Gate 27.2 forked builds for M5
    'Mac17,14',         # Covers Golden Gate 27.0 preinstalled build for M5
    'Mac18,1',          # Covers Golden Gate 27.0/27.2 forked builds for M6
    'Mac18,5',          # Covers Golden Gate 27.0 preinstalled build for M6
    'VirtualMac2,1'     # Always include
]

default_mac_device_extensions = {
    'iMac14,4': set([
        "iMac14,4",
        "iMac15,1-Late-2014",
        "iMac15,1-Mid-2015",
        "MacBook8,1",
        "MacBookAir6,1-2013",
        "MacBookAir6,1-2014",
        "MacBookAir6,2-2013",
        "MacBookAir6,2-2014",
        "MacBookPro11,1-Late-2013",
        "MacBookPro11,1-Mid-2014",
        "MacBookPro11,2-Late-2013",
        "MacBookPro11,2-Mid-2014",
        "MacBookPro11,3-Late-2013",
        "MacBookPro11,3-Mid-2014"
    ]),
    'MacBookAir7,1': set([
        "iMac16,1",
        "iMac16,2",
        "iMac16,2-4K",
        "iMac17,1",
        "MacBook9,1",
        "MacBookAir7,1",
        "MacBookAir7,2-2015",
        "MacBookAir7,2-2017",
        "MacBookPro11,4",
        "MacBookPro11,5",
        "MacBookPro12,1",
        "MacBookPro13,1",
        "MacBookPro13,2",
        "MacBookPro13,3",
        "Macmini7,1",
        "MacPro6,1"
    ]),
    'MacBookPro14,1': set([
        "iMac18,1",
        "iMac18,2",
        "iMac18,3",
        "MacBook10,1",
        "MacBookPro14,1",
        "MacBookPro14,2",
        "MacBookPro14,3"
    ]),
    'MacBookAir8,1': set([
        "iMac19,1",
        "iMac19,2",
        "iMac20,1",
        "iMac20,2",
        "iMacPro1,1",
        "MacBookAir8,1",
        "MacBookAir8,2",
        "MacBookAir9,1",
        "MacBookPro15,1-2018",
        "MacBookPro15,1-2019",
        "MacBookPro15,2-2018",
        "MacBookPro15,2-2019",
        "MacBookPro15,3-2018",
        "MacBookPro15,3-2019",
        "MacBookPro15,4",
        "MacBookPro16,1",
        "MacBookPro16,2",
        "MacBookPro16,3",
        "MacBookPro16,4",
        "Macmini8,1",
        "MacPro7,1",
        "MacPro7,1-Rack"
    ]),
    'MacBookAir9,1': set([
        "iMac19,1",
        "iMac19,2",
        "iMac20,1",
        "iMac20,2",
        "iMacPro1,1",
        "MacBookAir9,1",
        "MacBookPro15,1-2018",
        "MacBookPro15,1-2019",
        "MacBookPro15,2-2018",
        "MacBookPro15,2-2019",
        "MacBookPro15,3-2018",
        "MacBookPro15,3-2019",
        "MacBookPro15,4",
        "MacBookPro16,1",
        "MacBookPro16,2",
        "MacBookPro16,3",
        "MacBookPro16,4",
        "Macmini8,1",
        "MacPro7,1",
        "MacPro7,1-Rack"
    ]),
    'MacPro7,1': set([
        "iMac20,1",
        "iMac20,2",
        "MacBookPro16,1",
        "MacBookPro16,2",
        "MacBookPro16,4",
        "MacPro7,1",
        "MacPro7,1-Rack"
    ]),
    'MacBookPro17,1': set([
        'MacBookAir10,1',
        'MacBookPro17,1',
        'Macmini9,1',
        'iMac21,1',
        'iMac21,2',
        'Mac13,1',
        'Mac13,2',
    ]),
    'MacBookPro18,1': set([
        'MacBookPro18,1',
        'MacBookPro18,2',
        'MacBookPro18,3',
        'MacBookPro18,4',
    ]),
    'Mac14,2': set([
        'Mac14,2',
        'Mac14,7',
    ]),
    'Mac14,6': set([
        'Mac14,5',
        'Mac14,6',
        'Mac14,9',
        'Mac14,10',
    ]),
    'Mac14,3': set([
        'Mac14,3',
        'Mac14,12',
    ]),
    'Mac14,14': set([
        'Mac14,8',
        'Mac14,8-Rack',
        'Mac14,13',
        'Mac14,14',
    ]),
    'Mac15,3': set([
        'Mac15,3',
        'Mac15,4',
        'Mac15,5',
    ]),
    'Mac15,6': set([
        'Mac15,6',
        'Mac15,7',
        'Mac15,8',
        'Mac15,9',
        'Mac15,10',
        'Mac15,11',
    ]),
    'Mac15,12': set([
        'Mac15,12',
        'Mac15,13',
    ]),
    'Mac16,1': set([
        'Mac16,1',
        'Mac16,2',
        'Mac16,3',
        'Mac16,10',
    ]),
    'Mac16,5': set([
        'Mac16,5',
        'Mac16,6',
        'Mac16,7',
        'Mac16,8',
        'Mac16,11',
    ]),
    'Mac16,12': set([
        'Mac16,12',
        'Mac16,13',
    ]),
    'Mac16,9': set([
        'Mac15,14',
        'Mac16,9',
    ]),
    'Mac17,3': set([
        'Mac17,3',
        'Mac17,4'
    ]),
    'Mac17,6': set([
        'Mac17,6',
        'Mac17,7',
        'Mac17,8',
        'Mac17,9',
    ]),
    'Mac17,10': set([
        'Mac17,10',
        'Mac17,11',
        'Mac17,12',
        'Mac17,13',
    ]),
    'Mac17,14': set([
        'Mac17,14',
        'Mac17,15',
        'Mac17,16',
    ]),
    'Mac18,1': set([
        'Mac18,1',
        'Mac18,2',
    ]),
}

mac_device_additions = {
    '21F2081': [
        "iMac21,1",
        "iMac21,2",
        "Mac13,1",
        "Mac13,2",
        "MacBookAir10,1",
        "MacBookPro17,1",
        "MacBookPro18,1",
        "MacBookPro18,2",
        "MacBookPro18,3",
        "MacBookPro18,4",
        "Macmini9,1",
        "VirtualMac2,1"
    ],
    '24A8332': [
        "VirtualMac2,1"
    ],
    '24B2082': [
        "VirtualMac2,1"
    ],
    '24B2083': [
        "VirtualMac2,1"
    ],
    '24B2091': [
        "VirtualMac2,1"
    ],
    '25C2058': [
        'Mac17,5',
        "VirtualMac2,1"
    ],
    '25D2125': [
        "iMac21,1",
        "iMac21,2",
        "Mac13,1",
        "Mac13,2",
        "Mac14,2",
        "Mac14,3",
        "Mac14,5",
        "Mac14,6",
        "Mac14,7",
        "Mac14,8",
        "Mac14,8-Rack",
        "Mac14,9",
        "Mac14,10",
        "Mac14,12",
        "Mac14,13",
        "Mac14,14",
        "Mac14,15",
        "Mac15,3",
        "Mac15,4",
        "Mac15,5",
        "Mac15,6",
        "Mac15,7",
        "Mac15,8",
        "Mac15,9",
        "Mac15,10",
        "Mac15,11",
        "Mac15,12",
        "Mac15,13",
        "Mac15,14",
        "Mac16,1",
        "Mac16,2",
        "Mac16,3",
        "Mac16,5",
        "Mac16,6",
        "Mac16,7",
        "Mac16,8",
        "Mac16,9",
        "Mac16,10",
        "Mac16,11",
        "Mac16,12",
        "Mac16,13",
        "Mac17,2",
        "MacBookAir10,1",
        "MacBookPro17,1",
        "MacBookPro18,1",
        "MacBookPro18,2",
        "MacBookPro18,3",
        "MacBookPro18,4",
        "Macmini9,1",
        "VirtualMac2,1"
    ],
    '25D2150': [
        "iMac21,1",
        "iMac21,2",
        "Mac13,1",
        "Mac13,2",
        "Mac14,2",
        "Mac14,3",
        "Mac14,5",
        "Mac14,6",
        "Mac14,7",
        "Mac14,8",
        "Mac14,8-Rack",
        "Mac14,9",
        "Mac14,10",
        "Mac14,12",
        "Mac14,13",
        "Mac14,14",
        "Mac14,15",
        "Mac15,3",
        "Mac15,4",
        "Mac15,5",
        "Mac15,6",
        "Mac15,7",
        "Mac15,8",
        "Mac15,9",
        "Mac15,10",
        "Mac15,11",
        "Mac15,12",
        "Mac15,13",
        "Mac15,14",
        "Mac16,1",
        "Mac16,2",
        "Mac16,3",
        "Mac16,5",
        "Mac16,6",
        "Mac16,7",
        "Mac16,8",
        "Mac16,9",
        "Mac16,10",
        "Mac16,11",
        "Mac16,12",
        "Mac16,13",
        "Mac17,2",
        "MacBookAir10,1",
        "MacBookPro17,1",
        "MacBookPro18,1",
        "MacBookPro18,2",
        "MacBookPro18,3",
        "MacBookPro18,4",
        "Macmini9,1",
        "VirtualMac2,1"
    ],
    '26A425': [
        "iMac21,1",
        "iMac21,2",
        "Mac13,1",
        "Mac13,2",
        "Mac14,2",
        "Mac14,3",
        "Mac14,5",
        "Mac14,6",
        "Mac14,7",
        "Mac14,8",
        "Mac14,8-Rack",
        "Mac14,9",
        "Mac14,10",
        "Mac14,12",
        "Mac14,13",
        "Mac14,14",
        "Mac14,15",
        "Mac15,3",
        "Mac15,4",
        "Mac15,5",
        "Mac15,6",
        "Mac15,7",
        "Mac15,8",
        "Mac15,9",
        "Mac15,10",
        "Mac15,11",
        "Mac15,12",
        "Mac15,13",
        "Mac15,14",
        "Mac16,1",
        "Mac16,2",
        "Mac16,3",
        "Mac16,5",
        "Mac16,6",
        "Mac16,7",
        "Mac16,8",
        "Mac16,9",
        "Mac16,10",
        "Mac16,11",
        "Mac16,12",
        "Mac16,13",
        "Mac17,2",
        "Mac17,3",
        "Mac17,4",
        "Mac17,5",
        "Mac17,6",
        "Mac17,7",
        "Mac17,8",
        "Mac17,9",
        "MacBookAir10,1",
        "MacBookPro17,1",
        "MacBookPro18,1",
        "MacBookPro18,2",
        "MacBookPro18,3",
        "MacBookPro18,4",
        "Macmini9,1",
        "VirtualMac2,1"
    ]
}

choice_list = list(asset_audiences.keys())
choice_list.extend(list(asset_audiences_overrides.keys()))

parser = argparse.ArgumentParser()
parser.add_argument('-a', '--audience', default=['release'], nargs="+")
parser.add_argument('-b', '--build', action='append', nargs='+')
parser.add_argument('-d', '--devices', nargs='+')
parser.add_argument('-e', '--echo-request', action='store_true')
parser.add_argument('-i', '--include-rcs', action='store_true')
parser.add_argument('-m', '--include-recovery', action='store_true')
parser.add_argument('-n', '--no-prerequisites', action='store_true')
parser.add_argument('-o', '--os', action='append', choices=choice_list)
parser.add_argument('-p', '--only-prerequisites', action='store_true')
parser.add_argument('-q', '--quiet', action='store_true')
parser.add_argument('-r', '--rsr', action='store_true')
parser.add_argument('-s', '--suffix', default="")
parser.add_argument('-t', '--time-delay', type=int, default=0, choices=range(0,91))
parser.add_argument('-u', '--update-type')
args = parser.parse_args()

file_name_base = f"import-ota-{args.suffix}" if args.suffix else "import-ota"

is_rc = args.update_type == 'rc'
is_next_major = args.update_type == 'next'
skip_delta_os_map = {}
if args.os and args.build:
    parsed_args = dict(zip(args.os, args.build))
else:
    with Path('tasks/latest_builds.json').open(encoding="utf-8") as open_latest_builds_file:
        latest_builds = json.load(open_latest_builds_file)
    beta_builds = is_next_major or any((x for x in args.audience if x in ['beta', 'developer', 'appleseed', 'public']))
    parsed_args = {}
    for os_str, types in latest_builds.items():
        if args.os and os_str not in args.os: continue
        if os_str not in choice_list: continue
        parsed_args.setdefault(os_str, [])
        if is_rc:
            if latest_builds[os_str].get('rc'):
                parsed_args[os_str].extend(latest_builds[os_str]['rc'])
            else:
                if os_str != 'macOS':
                    parsed_args[os_str].extend(latest_builds[os_str]['release'])
                if os_str in ['macOS', 'watchOS']:
                    parsed_args[os_str].extend(latest_builds[os_str]['beta'])
                else:
                    skip_delta_os_map[os_str] = True
                if os_str == 'watchOS':
                    parsed_args[os_str] = list(set(parsed_args[os_str]))
        else:
            if is_next_major:
                parsed_args[os_str].extend(latest_builds[os_str]['next'])
            build_key = 'beta' if beta_builds else 'release'
            if not latest_builds[os_str].get(build_key):
                del parsed_args[os_str]
                continue
            parsed_args[os_str].extend(latest_builds[os_str][build_key])
            if latest_builds[os_str].get('rc') and args.include_rcs:
                parsed_args[os_str].extend(latest_builds[os_str]['rc'])
        if args.rsr:
            parsed_args[os_str] = [parsed_args[os_str][-1]]

for os_str in parsed_args.keys():
    skip_delta_os_map.setdefault(os_str, args.no_prerequisites)

minimum_compatibility = 0
maximum_compatibility = 1000
if parsed_args.get('watchOS'):
    compatibility_builds = sorted(parsed_args['watchOS'])
    def generate_build_compatibility_version(target_build):
        return ((int(target_build[0:2]) - 12) * 2) + 4

    minimum_compatibility = generate_build_compatibility_version(compatibility_builds[0]) - 1
    maximum_compatibility = generate_build_compatibility_version(compatibility_builds[-1]) + 1

if args.rsr:
    parsed_args = {k:v for (k,v) in parsed_args.items() if k in ['macOS', 'iOS', 'iPadOS']}

board_ids = {}
build_versions = {}
restore_versions = {}

newly_discovered_versions = {}

ota_list = {}

failed_urls = set()

def get_decryption_key(url, fcs_response):
    if url in failed_urls:
        raise Exception()
    enc_request = base64.b64decode(fcs_response["enc-request"])
    wrapped_key = base64.b64decode(fcs_response["wrapped-key"])
    r = session.get(url, timeout=10)
    try:
        r.raise_for_status()
    except Exception as e:
        failed_urls.add(url)
        print(e)
        raise

    privkey = KEMKey.from_pem(r.text)

    recipient = suite.create_recipient_context(enc_request, privkey)
    pt = recipient.open(wrapped_key)
    return base64.b64encode(pt).decode()

def generate_restore_version(build_number):
    if not restore_versions.get(build_number):
        match = re.match(r"(\d+)([A-Z])(\d+)([A-z])?", build_number)
        match_groups = match.groups()
        kernel_version = int(match_groups[0])
        build_letter = match_groups[1]
        if len(match_groups[2]) == 5:
            build_iteration = int(match_groups[2][:-1])
            build_suffix = match_groups[2][-1:]
        else:
            build_iteration = int(match_groups[2])
            build_suffix = match_groups[3]

        divisor = 1000
        if build_number.startswith('20G1'):
            divisor = 10000

        restore_pieces = []

        restore_pieces.append(kernel_version)
        restore_pieces.append(ord(build_letter) - 64)
        restore_pieces.append(build_iteration % divisor)
        restore_pieces.append(int(build_iteration / divisor))
        if build_suffix and build_suffix.isnumeric():
            restore_pieces.append(build_suffix)
        else:
            restore_pieces.append(ord(build_suffix) - 96 if build_suffix else '0')

        restore_versions[build_number] = f"{'.'.join([str(piece) for piece in restore_pieces])},0"

    return restore_versions[build_number]

def get_board_ids(identifier):
    if not board_ids.get(identifier):
        device_path = list(Path('deviceFiles').rglob(f"{identifier}.json"))[0]
        with device_path.open(encoding="utf-8") as open_devices_file:
            device_data = json.load(open_devices_file)

        if device_data.get('iBridge'):
            device_path = Path(f"deviceFiles/iBridge/{device_data['iBridge']}.json")
            with device_path.open(encoding="utf-8") as open_devices_file:
                device_data = json.load(open_devices_file)
            # iBridge board IDs need to be upper-cased
            device_data['board'] = device_data['board'].upper()
        if isinstance(device_data['board'], list):
            board_ids[identifier] = device_data['board']
        else:
            board_ids[identifier] = [device_data['board']]
    return board_ids[identifier]

def get_build_version(target_os_str, target_build):
    if not build_versions.get(f"{target_os_str}-{target_build}"):
        try:
            version_path = list(Path(f'osFiles/{target_os_str}').rglob(f'{target_build}.json'))[0]
            with version_path.open(encoding="utf-8") as open_version_file:
                version_data = json.load(open_version_file)
            build_versions[f"{target_os_str}-{target_build}"] = version_data['version']
        except (FileNotFoundError, IndexError):
            if target_os_str == 'iPadOS':
                build_versions[f"{target_os_str}-{target_build}"] = get_build_version('iOS', target_build)
            elif target_os_str == 'iOS':
                build_versions[f"{target_os_str}-{target_build}"] = get_build_version('iPadOS', target_build)
            else:
                build_versions[f"{target_os_str}-{target_build}"] = 'N/A'

    return build_versions[f"{target_os_str}-{target_build}"]

def call_pallas(device_name, board_id, os_version, os_build, target_os_str, asset_audience, is_rsr, time_delay, asset_type, counter=5):
    update_type = update_types[asset_type]
    if is_rsr:
        asset_type = asset_type.replace('SoftwareUpdate', 'SplatSoftwareUpdate')
    additional_audiences = set()

    request = {
        "ClientVersion": 2,
        "CertIssuanceDay": "2026-11-04",
        "AssetType": f"com.apple.MobileAsset.{asset_type}",
        "AssetAudience": asset_audience,
        # Device name might have an AppleDB-specific suffix; remove this when calling Pallas
        "ProductType": device_name.split("-")[0],
        "HWModelStr": board_id,
        # Ensure no beta suffix is included
        "ProductVersion": os_version.split(" ")[0],
        "Build": os_build,
        "BuildVersion": os_build
    }
    if target_os_str in ['iOS', 'iPadOS', 'macOS']:
        request['RestoreVersion'] = generate_restore_version(os_build)
    # elif target_os_str == 'watchOS':
    #     request['DeviceName'] = 'Apple Watch'
    #     request['MinCompanionCompatibilityVersion'] = minimum_compatibility
    #     request['MaxCompanionCompatibilityVersion'] = maximum_compatibility

    if "beta" in os_version.lower() and target_os_str in ['audioOS', 'HomeView Software', 'iOS', 'iPadOS', 'tvOS', 'visionOS']:
        request['ReleaseType'] = 'Beta'

    if time_delay > 0:
        request['DelayPeriod'] = time_delay
        request['DelayRequested'] = True
        request['Supervised'] = True

    if args.echo_request:
        print(json.dumps(request))

    response = session.post("https://gdmf.apple.com/v2/assets", json=request, headers={"Content-Type": "application/json"}, verify=False)

    try:
        response.raise_for_status()
    except requests.HTTPError:
        if response.status_code == 404:
            return
        if counter == 0:
            print(json.dumps(request))
            raise
        call_pallas(device_name, board_id, os_version, os_build, target_os_str, asset_audience, is_rsr, time_delay, asset_type, counter - 1)
    else:
        parsed_response = json.loads(base64.b64decode(response.text.split('.')[1] + '==', validate=False))
        assets = parsed_response.get('Assets', [])
        full_relative_url = None
        for asset in assets:
            if update_type == 'recovery' and os_str in ['iOS', 'iPadOS'] and ((asset['SupportedDevices'][0].startswith('iPad')) != (os_str == 'iPadOS')): continue
            if asset.get("AlternateAssetAudienceUUID"):
                additional_audiences.add(asset["AlternateAssetAudienceUUID"])

            updated_build = asset['Build']
            # ensure deltas from beta builds to release builds are properly filtered out as noise as well if the target build is known
            delta_from_beta = re.search(r"(6\d{3})", updated_build)
            if delta_from_beta:
                updated_build = updated_build.replace(delta_from_beta.group(), str(int(delta_from_beta.group()) - 6000))
                if asset.get('RestoreVersion'):
                    updated_restore_version = asset['RestoreVersion'].split(".")
                    updated_restore_version[3] = '0'
                    asset['RestoreVersion'] = ".".join(updated_restore_version)
            if build_versions.get(f"{target_os_str}-{updated_build}") or updated_build in parsed_args.get(target_os_str, []):
                continue

            cleaned_os_version = asset['OSVersion'].removeprefix('9.9.')

            if updated_build in ignore_result_builds.get(os_str, []): continue
            link = f"{asset['__BaseURL']}{asset['__RelativePath']}"
            response_os_str = target_os_str
            if target_os_str == "iOS" and packaging.version.parse(cleaned_os_version.split(" ")[0]) >= packaging.version.parse("13.0") and device_name.startswith('iPad'):
                response_os_str = "iPadOS"
            if not ota_list.get(f"{response_os_str}-{updated_build}"):
                base_details = {
                    'osStr': response_os_str,
                    'version': cleaned_os_version,
                    'released': parsed_response['PostingDate'],
                    'build': updated_build,
                    'buildTrain': asset.get('TrainName'),
                    'restoreVersion': asset.get('RestoreVersion'),
                    'sources': {}
                }
                if is_rsr:
                    base_details['rsr'] = True
                    base_details['versionExtra'] = asset.get('ProductVersionExtra')
                if asset.get('BridgeVersionInfo'):
                    base_details['bridgeVersionInfo'] = {
                        'BridgeProductBuildVersion': asset['BridgeVersionInfo']['BridgeProductBuildVersion'],
                        'BridgeVersion': asset["BridgeVersionInfo"]["BridgeVersion"]
                    }
                ota_list[f"{response_os_str}-{updated_build}"] = base_details
            if not ota_list[f"{response_os_str}-{updated_build}"]['sources'].get(link):
                if asset.get('_IsEncrypted', False) and not asset.get('ArchiveDecryptionKey'):
                    asset['ArchiveDecryptionKey'] = get_decryption_key(asset['__FCSKeyURL'], json.loads(asset['__FCSResponse']))
                ota_list[f"{response_os_str}-{updated_build}"]['sources'][link] = {
                    "prerequisites": set(),
                    "deviceMap": set(),
                    "boardMap": set(),
                    "updateType": update_type,
                    "links": [{
                        "url": link,
                        "key": asset.get('ArchiveDecryptionKey')
                    }]
                }
            ota_list[f"{response_os_str}-{updated_build}"]['sources'][link]["deviceMap"].update(asset.get('SupportedDevices', [device_name]))
            # iPhone11,4 is weird; nothing comes back from Pallas, but it's in the BuildManifest for the actual zip in this scenario
            if ota_list[f"{response_os_str}-{updated_build}"]['sources'][link]["deviceMap"].intersection({"iPhone11,2", "iPhone11,6"}) == {"iPhone11,2", "iPhone11,6"}:
                ota_list[f"{response_os_str}-{updated_build}"]['sources'][link]["deviceMap"].add("iPhone11,4")
            ota_list[f"{response_os_str}-{updated_build}"]['sources'][link]["boardMap"].update(asset.get('SupportedDeviceModels', [board_id]))
            if asset.get('PrerequisiteBuild') and asset.get('AllowableOTA', True) and full_relative_url != link:
                ota_list[f"{response_os_str}-{updated_build}"]['sources'][link]['prerequisites'].add(asset['PrerequisiteBuild'])
                for additional_build in added_builds.get(asset['PrerequisiteBuild'], []):
                    if '|' in additional_build:
                        additional_build_split = additional_build.split('|')
                        if additional_build_split[0] in ota_list[f"{response_os_str}-{updated_build}"]['sources'][link]['prerequisites']:
                            continue
                        ota_list[f"{response_os_str}-{updated_build}"]['sources'][link]['prerequisites'].add(additional_build_split[1])
                    elif '-' in additional_build:
                        additional_build_split = additional_build.split('-')
                        if updated_build.startswith(additional_build_split[0]):
                            ota_list[f"{response_os_str}-{updated_build}"]['sources'][link]['prerequisites'].add(additional_build_split[1])
                    elif ';' in additional_build:
                        additional_build_split = additional_build.split(';')
                        if response_os_str == additional_build_split[0]:
                            ota_list[f"{response_os_str}-{updated_build}"]['sources'][link]['prerequisites'].add(additional_build_split[1])
                    else:
                        ota_list[f"{response_os_str}-{updated_build}"]['sources'][link]['prerequisites'].add(additional_build)
            else:
                full_relative_url = link
                ota_list[f"{response_os_str}-{updated_build}"]['sources'][link]['prerequisites'].clear()

            if asset.get('TrainName') and not ota_list[f"{response_os_str}-{updated_build}"].get('buildTrain'):
                ota_list[f"{response_os_str}-{updated_build}"]['buildTrain'] = asset['TrainName']

            newly_discovered_versions.setdefault(response_os_str, {})[updated_build] = cleaned_os_version

        for additional_audience in additional_audiences:
            call_pallas(device_name, board_id, os_version, os_build, target_os_str, additional_audience, is_rsr, time_delay, asset_type)

def merge_dicts(original, additional):
    for k in additional.keys():
        if original.get(k):
            original[k] = [original[k], additional[k]]
        else:
            original[k] = additional[k]
    return original

beta_specific_types = ['developer', 'appleseed', 'public']
for (os_str, builds) in parsed_args.items():
    recovery_assets_called = {}
    if not args.quiet:
        print(f"Checking {os_str}")
    target_asset_audiences = asset_audiences[asset_audiences_overrides.get(os_str, os_str)]
    for build in builds:
        if not args.quiet:
            print(f"\tChecking {build}")
        kern_version = re.search(r"\d+(?=[a-zA-Z])", build)
        assert kern_version
        kern_version = kern_version.group()
        kern_offset = kernel_marketing_version_offset_map.get(os_str, default_kernel_marketing_version_offset)
        if int(kern_version) < (25 if os_str == 'macOS' else 23):
            calculated_version = int(kern_version) - kern_offset
        else:
            calculated_version = int(kern_version) + (1 if os_str == 'macOS' else 3)
        audiences = []
        raw_audiences = args.audience
        unfiltered_audiences = {}
        if 'alternate' in raw_audiences:
            for sub_type in beta_specific_types:
                if target_asset_audiences['alternate'].get(sub_type):
                    target_asset_audiences[sub_type] = merge_dicts(target_asset_audiences[sub_type], target_asset_audiences['alternate'][sub_type])
            if target_asset_audiences['alternate'].get('release'):
                target_asset_audiences['release'] = [target_asset_audiences['release'], target_asset_audiences['alternate']['release']]
            raw_audiences.remove('alternate')
            if not raw_audiences:
                raw_audiences.append('release')
        for audience in raw_audiences:
            if audience == 'beta':
                desired_audiences = target_asset_audiences.get('developer', target_asset_audiences.get('appleseed', {}))

                values = [v for k,v in desired_audiences.items() if (calculated_version == int(k)) or (calculated_version < int(k) and calculated_version not in legacy_versions.get(os_str, []))]
                for value in values:
                    if not value:
                        continue
                    if isinstance(value, list):
                        audiences.extend(value)
                    else:
                        audiences.append(value)
            elif audience in beta_specific_types:
                if target_asset_audiences.get(audience):
                    values = [v for k,v in target_asset_audiences[audience].items() if calculated_version <= int(k)]
                    for value in values:
                        if not value:
                            continue
                        if isinstance(value, list):
                            audiences.extend(value)
                        else:
                            audiences.append(value)
            elif audience == 'release':
                if isinstance(target_asset_audiences['release'], list):
                    audiences.extend(target_asset_audiences['release'])
                else:
                    audiences.append(target_asset_audiences['release'])
            else:
                try:
                    uuid.UUID(audience)
                    audiences.append(audience)
                except ValueError:
                    print(f"Invalid audience {audience}, skipping")
                    continue
        build_path = list(Path(f"osFiles/{os_str}").glob(f"{kern_version}x*"))[0].joinpath(f"{build}.json")
        devices = {}
        build_data = {}
        try:
            with build_path.open(encoding="utf-8") as open_build_file:
                build_data = json.load(open_build_file)
        except FileNotFoundError:
            print(f"Bad path - {build_path}")
            continue
        build_versions[f"{os_str}-{build}"] = build_data['version']

        for device in build_data['deviceMap']:
            device = device.split("-", 1)[0]
            if args.devices and device not in args.devices:
                continue
            if os_str == 'macOS' and not args.devices and device not in default_mac_devices:
                continue
            devices.setdefault(device, {
                'boards': get_board_ids(device),
                'builds': {}
            })

        # RSRs are only for the latest version
        if not args.rsr and not skip_delta_os_map[os_str]:
            for source in build_data.get("sources", []):
                if not source.get('prerequisiteBuild'):
                    continue

                if args.devices:
                    current_devices = set(args.devices).intersection(set(source['deviceMap']))
                    if current_devices:
                        current_devices = list(current_devices)
                    else:
                        continue
                elif os_str == 'macOS':
                    current_devices = set(default_mac_devices).intersection(set(source['deviceMap']))
                    if current_devices:
                        current_devices = list(current_devices)
                    else:
                        continue
                else:
                    current_devices = source['deviceMap']

                current_devices = set([x.split("-")[0] for x in current_devices])

                prerequisite_builds = source['prerequisiteBuild']
                if not isinstance(prerequisite_builds, list):
                    prerequisite_builds = [prerequisite_builds]

                for current_device in current_devices:
                    for prerequisite_build in prerequisite_builds:
                        if prerequisite_build in ignore_builds.get(os_str, []):
                            continue
                        devices[current_device]['builds'][prerequisite_build] = get_build_version(os_str, prerequisite_build)

        for key, value in devices.items():
            if not args.quiet:
                print(f"\t\tChecking {key}")
            for board in value['boards']:
                for audience in audiences:
                    recovery_assets_called.setdefault(audience, set())
                    for asset_type_name in asset_types.get(os_str, asset_types['default']):
                        if asset_type_name in recovery_assets_called[audience] and os_str != 'macOS': continue
                        recovery_asset = asset_type_name.startswith('SFR') or 'RecoveryOS' in asset_type_name
                        if recovery_asset and not args.include_recovery:
                            recovery_assets_called[audience].add(asset_type_name)
                            continue
                        if not (args.no_prerequisites or os_str in ['tvOS'] or recovery_asset):
                            for prerequisite_build, version in value['builds'].items():
                                call_pallas(key, board, version, prerequisite_build, os_str, audience, args.rsr, args.time_delay, asset_type_name)
                        call_pallas(key, board, build_data['version'], build, os_str, audience, args.rsr, args.time_delay, asset_type_name)
                        if recovery_asset:
                            recovery_assets_called[audience].add(asset_type_name)
                            continue

                        new_version_builds = sorted([x for x in newly_discovered_versions.get(os_str, {}).keys() if x < build])
                        if os_str not in ['tvOS']:
                            for new_build in new_version_builds:
                                call_pallas(key, board, newly_discovered_versions[os_str][new_build], new_build, os_str, audience, args.rsr, args.time_delay, asset_type_name)

missing_decryption_keys = set()
builds = set()
for key, value in ota_list.items():
    sources = []
    builds.add(value['build'])
    for source in value['sources'].values():
        if args.only_prerequisites and not source['prerequisites']:
            continue
        if source['links'][0]['url'].endswith('.aea') and not source['links'][0]['key']:
            missing_key = f"{value['osStr']}-{'/'.join(source['prerequisites'])}"
            if value['osStr'] == 'macOS':
                suffix = 'Intel' if 'MacPro7,1' in source['deviceMap'] else 'AS'
            else:
                suffix = source['deviceMap'][0]
            missing_decryption_keys.add(f"{missing_key}-{suffix}")
        if value['osStr'] == 'macOS':
            source_device_map = set()
            for device in source['deviceMap']:
                source_device_map.add(device)
                if default_mac_device_extensions.get(device):
                    source_device_map.update(default_mac_device_extensions[device])
            source['deviceMap'] = source_device_map
            if bool(set(mac_device_additions.keys()).intersection(source['prerequisites'])):
                for prerequisite in source['prerequisites']:
                    source['deviceMap'].update(mac_device_additions.get(prerequisite, []))
            source['boardMap'] = set()
        source['deviceMap'] = sorted(list(source['deviceMap']), key=device_sort)
        source['prerequisites'] = sorted(list(source['prerequisites']), key=build_number_sort)
        source['boardMap'] = sorted(list(source['boardMap']))
        sources.append(source)
    ota_list[key]['sources'] = sources
print(sorted(builds, key=build_number_sort))
if bool(ota_list.keys()):
    if not args.quiet:
        print(f"{len([x for x in ota_list.values() for y in x['sources'] for z in y['links']])} links added")
    if missing_decryption_keys:
        print(f"Missing decryption keys: {sorted(missing_decryption_keys)}")
    _ = [i.unlink() for i in Path.cwd().glob(f"{file_name_base}.*") if i.is_file()]
    with Path(f"{file_name_base}.json").open("w", encoding="utf-8") as open_result_file:
        json.dump(list(ota_list.values()), open_result_file, indent=4, cls=SetEncoder)
