#!/usr/bin/env python3

import json
import os
import re
import sys
import string
from pathlib import Path

import dateutil.parser
import lxml.html
import requests
from lxml.etree import _Element as Element  # pylint: disable=no-name-in-module

HEADERS = {}

# If you have a proxy to access the dev portal, pass it on the command line, set the DEV_PORTAL_PROXY environment variable, or set it here
# Otherwise, leave it blank and save the HTML to import_raw.html
if sys.argv[1:]:
    DEV_PORTAL_PROXY = sys.argv[1].strip()
elif os.environ.get("DEV_PORTAL_PROXY"):
    DEV_PORTAL_PROXY = os.environ["DEV_PORTAL_PROXY"].strip()
else:
    DEV_PORTAL_PROXY = ""  # Set your proxy here

if sys.argv[2:]:
    DEV_AUTH_VALUE = sys.argv[2]
elif os.environ.get("DEV_AUTH_VALUE"):
    DEV_AUTH_VALUE = os.environ["DEV_AUTH_VALUE"].strip()
else:
    DEV_AUTH_VALUE = ""  # Set your value here for an authorization header

if DEV_AUTH_VALUE:
    HEADERS = {"Authorization": DEV_AUTH_VALUE}

if DEV_PORTAL_PROXY:
    result = requests.get(DEV_PORTAL_PROXY, headers=HEADERS, timeout=30)
    result.raise_for_status()

    Path("import_raw.html").write_bytes(result.content)

element = lxml.html.fromstring(Path("import_raw.html").read_text("utf-8"))

sections = element.xpath(".//section")
for section in sections:
    if "section-downloads" in section.attrib.get("class", ""):
        element = section
        break

group: Element

out = []

HEADING_PATTERN = re.compile(r"(?P<os_str>^\w+OS|\w+\sSoftware) (?P<version>\d+(\.\d+(\.\d+)?)?)(?P<additional> .+)?")

skip_builds = [
    # old builds still listed
    "23G90",    # iOS/iPadOS 26.6.2
    "23L773",   # tvOS 26.6
    "23O780",   # visionOS 26.6.1
    "23U67",    # watchOS 26.6
    "25G83",    # macOS 26.6.2
    # current releases
    '16H88',    # iOS/"iPadOS" 12.5.8
    '19H422',   # iOS/iPadOS 15.8.8
    '20H392',   # iOS/iPadOS 16.7.16
    '21H461',   # iPadOS 17.7.11
    "22H390",   # iOS/iPadOS 18.7.12
    "23H226",   # iPadOS 26.7.4
    "24B156",   # iOS/iPadOS 27.2.1
    "24B91034", # iOS/iPadOS 27.2.1
    "24K157",   # tvOS 27.2.1
    "24N124",   # visionOS 27.2.1
    "24S132",   # watchOS 27.2.1
    "26B131",   # macOS 27.2.1
    "24C69",    # iOS/iPadOS 27.3
    "24K312",   # tvOS 27.3
    "24N311",   # visionOS 27.3
    "24S310",   # watchOS 27.3
    "24V669",   # HomeView 27.3
    "26C62",    # macOS 27.3
    # betas
    "24D5036h", # iOS 27.3
    "24K5531f", # tvOS 27.3
    "24N5531g", # visionOS 27.3
    "24S5531e", # watchOS 27.3
    "26D5036g", # macOS 27.3
]

for group in element.xpath(".//h3/.."):
    name: str = group.find("h3", None).text.strip()
    match = HEADING_PATTERN.match(name)
    if not match:
        if name.startswith("Device Support"):
            # Bruh
            continue
        assert match, f"Name does not match pattern: {name}"
    version = match.groupdict()["version"]
    if "." not in version:
        version += ".0"
    data = {"osStr": match.groupdict()["os_str"], "version": version + (match.groupdict()["additional"] or "").replace("\u00a0", " ").replace("Release Candidate", "RC")}

    build_info_container: list[Element] = group.xpath("./ul[@class='version typography-caption']")
    if not build_info_container:
        continue
    build_info_raw = [i.strip() for i in build_info_container[0].itertext(None) if i.strip()]
    build_info = dict(zip(build_info_raw[::2], build_info_raw[1::2]))
    data.update({i.lower(): v for i, v in build_info.items()})
    if data["build"] in skip_builds: continue

    if "released" in data:
        data["released"] = dateutil.parser.parse(data["released"]).strftime("%Y-%m-%d")

    direct_download = group.xpath("..//a[@class='button direct-download']")
    has_profile_download = bool(direct_download)

    try:
        links: Element = group.xpath(".//div/ul/li/a/../..")[0]
        for i in links.iterchildren(None):
            if isinstance(i, lxml.html.HtmlComment):
                print('COMMENTED-OUT LINK')
                print(i)
                continue
            device = i.find("a", None).text.strip()
            url = i.find("a", None).attrib["href"].strip()
            if url.startswith("/"):
                url = "https://developer.apple.com" + url
            build = i.find("p", None).text.strip()
            # HACK: dev portal builds are inconsistent
            if build[2] not in string.ascii_uppercase:
                build = build[1:]
            if build not in build_info["Build"].split(" | "):
                print(f"WARNING: {build_info['Build']} isn't the same as {build} ({device}), skipping")
                continue

            # HACK: dev portal links are inconsistent
            if url.startswith('hhttp'):
                url = url[1:]
            elif url.startswith('ttp'):
                url = f"h{url}"

            data.setdefault("links", []).append({"device": device, "url": url, "build": build})
    except IndexError:
        if direct_download and direct_download[0].attrib["href"].endswith('.ipsw'):
            has_profile_download = False
            data.setdefault("links", []).append({"device": 'Mac computers with Apple Silicon', "url": direct_download[0].attrib["href"].replace("hhttp", "http"), "build": build})
        else:
            assert data["osStr"] == "watchOS" or data['osStr'] == 'tvOS' or (
                any(("macappstore" in i.get("href") or "apps.apple.com" in i.get("href")) for i in group.findall(".//a"))  # type: ignore
                and data["osStr"] == "macOS"
                and "beta" not in data["version"].lower()
            )

    
    if has_profile_download:
        data["profile_link"] = direct_download[0].attrib["href"]

    out.append(data)

if bool(out):
    print([f"{d['osStr']} {d['version']} ({len(d.get('links', []))})" for d in out])
    _ = [i.unlink() for i in Path.cwd().glob("import.*") if i.is_file()]
    with Path("import.json").open("w", encoding="utf-8") as open_import_file:
        json.dump(out, open_import_file, indent=4)
else:
    print([])
