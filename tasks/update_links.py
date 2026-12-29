#!/usr/bin/env python3

import base64
import random
import json
import queue
import string
import sys
import threading
import time
import argparse
from pathlib import Path
from typing import Collection
from urllib.parse import urlparse

import requests
import requests.adapters
import urllib3
from link_info import needs_auth, needs_apple_auth, needs_apple_auth_exception, no_head, needs_cache_bust, stop_remaking_active, apple_auth_token, no_check
from sort_os_files import sort_os_file
from sort_device_files import sort_device_file

# Disable SSL warnings, because Apple's SSL is broken
urllib3.disable_warnings()
# urllib3.add_stderr_logger()

success_map = {}


class ProcessFileThread(threading.Thread):
    def __init__(self, file_queue: queue.Queue, print_queue: queue.Queue, use_network=True, name=None, active_only=False, notes_only=False, domain_list=None):
        self.file_queue: queue.Queue = file_queue
        self.print_queue: queue.Queue = print_queue
        self.use_network = use_network
        self.session = requests.Session()
        self.has_apple_auth = apple_auth_token != ''
        self.active_only = active_only
        self.notes_only = notes_only
        self.domain_list = [] if domain_list is None else domain_list
        adapter = requests.adapters.HTTPAdapter(max_retries=10, pool_connections=16)
        self.session.mount("https://", adapter)
        self.session.mount("http://", adapter)
        # self.session_map: dict[str, requests.Session] = {}
        super().__init__(name=name)

    def process_sources(self, sources, file_name):
        for source in sources:
            if source.get("skipUpdateLinks"):
                continue
            links = source.setdefault("links", [])
            for link in links:
                url = link["url"]
                hostname = urlparse(url).hostname
                if self.domain_list and hostname not in self.domain_list:
                    # explicitly not checking this domain
                    continue
                if url in success_map:
                    # Skip ones we've already processed
                    link["active"] = success_map[url]
                    continue

                if hostname in no_check:
                    # skip checking this
                    continue

                if hostname in needs_auth or (hostname in needs_apple_auth and not self.has_apple_auth and not any([x for x in needs_apple_auth_exception if x in url])):
                    # We don't have credentials for this host, don't touch active status
                    # link["active"] = True
                    continue

                if not self.use_network:
                    # Network disabled, don't touch active status
                    # link["active"] = True
                    continue

                if self.active_only and link.get("active") is False:
                    success_map[url] = link["active"]
                    continue

                successful_hit = False

                resp = None

                for _ in range(10):
                    try:
                        if hostname in no_head:
                            resp = self.session.get(
                                url,
                                headers={"User-Agent": "softwareupdated (unknown version) CFNetwork/808.1.4 Darwin/16.1.0"},
                                verify=False,
                                stream=True,
                            )
                        elif hostname in needs_apple_auth and not any([x for x in needs_apple_auth_exception if x in url]):
                            resp = self.session.head(
                                url.replace('developer.apple.com/services-account/download?path=', 'download.developer.apple.com'),
                                headers={
                                    "User-Agent": "softwareupdated (unknown version) CFNetwork/808.1.4 Darwin/16.1.0",
                                    "cookie": f"ADCDownloadAuth={apple_auth_token}"
                                },
                                verify=False,
                                allow_redirects=True,
                            )
                        else:
                            if hostname in needs_cache_bust:
                                suffix = f'?{"".join(random.choices(string.ascii_letters, k=5))}cachebust{random.randint(100, 1000)}'
                            else:
                                suffix = ''
                            resp = self.session.head(
                                f"{url}{suffix}",
                                headers={"User-Agent": "softwareupdated (unknown version) CFNetwork/808.1.4 Darwin/16.1.0"},
                                verify=False,
                                allow_redirects=True,
                            )
                    except requests.ConnectionError:
                        print("Warning: retrying connection error")
                        time.sleep(1)
                        continue
                    else:
                        break
                else:
                    raise Exception(f"Failed to connect to {url}") #pylint: disable=broad-exception-raised

                if hostname in no_head:
                    resp.close()

                if not link.get("active", True) and hostname in stop_remaking_active:
                    successful_hit = False
                elif resp.status_code == 200:
                    successful_hit = 'unauthorized' not in resp.url and not resp.url.endswith("/docs")
                elif resp.status_code in (400, 401, 403, 404):
                    # Dead link
                    successful_hit = False
                else:  # Leave it be
                    raise Exception(f"Unknown status code for {url}: {resp.status_code}") #pylint: disable=broad-exception-raised

                success_map[url] = link["active"] = successful_hit

                if successful_hit:
                    for hdr, lcl in [("x-amz-meta-digest-sha256", "sha2-256"), ("x-amz-meta-digest-sh1", "sha1")]:
                        if hdr not in resp.headers:
                            continue

                        source.setdefault("hashes", {})[lcl] = resp.headers[hdr]

                    if "Content-MD5" in resp.headers:
                        # The hash is encoded as base64, we need to decode it
                        source.setdefault("hashes", {})["md5"] = base64.b64decode(resp.headers["Content-MD5"]).hex()

                    if "ETag" in resp.headers:
                        def is_hex(s):
                            return all(c in string.hexdigits for c in s)

                        potential_hash = resp.headers["ETag"][1:-1]

                        if len(potential_hash) == 32 and is_hex(potential_hash):
                            # Seen from updates.cdn-apple.com and presumably also appldnld.apple.com
                            source.setdefault("hashes", {})["md5"] = potential_hash
                        elif len(potential_hash) > 33 and is_hex(potential_hash[:32]) and potential_hash[32] == ":":
                            # <md5>:<unix epoch>
                            # Seen on download.info.apple.com (Server: AkamaiNetStorage)
                            source.setdefault("hashes", {})["md5"] = potential_hash[:32]
                        elif len(potential_hash) > 33 and potential_hash[32] == "-":
                            # skip noise when processing large numbers of files
                            pass
                        else:
                            print(f"Unknown ETag type: {resp.headers['ETag']}, ignoring")

                    if resp.reason == 'Partial Content':
                        print(
                            f"Warning: {file_name}: {url} response only showing partial size of {resp.headers['Content-Length']}"
                        )
                        continue
                    
                    if int(resp.headers["Content-Length"]) > 1000:
                        if "size" in source and source["size"] != int(resp.headers["Content-Length"]):
                            print(
                                f"Warning: {file_name}: Size mismatch for {url}; expected {source['size']} but got {resp.headers['Content-Length']}"
                            )

                        source["size"] = int(resp.headers["Content-Length"])
                    else:
                        print(
                            f"Warning: {file_name}: Size too small ({resp.headers['Content-Length']}) for {url}"
                        )

                # self.print_queue.put("Processed a link")
        return sources

    def process_link(self, url, current_status):
        updated_status = current_status
        hostname = urlparse(url).hostname
        if (self.domain_list and hostname not in self.domain_list) or (hostname in stop_remaking_active and not current_status):
            # explicitly not checking this link
            return current_status
        if url in success_map:
            # Skip ones we've already processed
            updated_status = success_map[url]
            return updated_status

        if hostname in no_check:
            # skip checking this
            return updated_status

        if hostname in needs_auth or (hostname in needs_apple_auth and not self.has_apple_auth and not any([x for x in needs_apple_auth_exception if x in url])):
            # We don't have credentials for this host, don't touch active status
            return current_status

        if not self.use_network:
            # Network disabled, don't touch active status
            return current_status
        
        if self.active_only and not current_status:
            success_map[url] = current_status
            return current_status

        successful_hit = False

        resp = None

        for _ in range(10):
            try:
                if hostname in no_head:
                    resp = self.session.get(
                        url,
                        headers={"User-Agent": "softwareupdated (unknown version) CFNetwork/808.1.4 Darwin/16.1.0"},
                        verify=False,
                        stream=True,
                    )
                elif hostname in needs_apple_auth and not any([x for x in needs_apple_auth_exception if x in url]):
                    resp = self.session.head(
                        url.replace('developer.apple.com/services-account/download?path=', 'download.developer.apple.com'),
                        headers={
                            "User-Agent": "softwareupdated (unknown version) CFNetwork/808.1.4 Darwin/16.1.0",
                            "cookie": f"ADCDownloadAuth={apple_auth_token}"
                        },
                        verify=False,
                        allow_redirects=True,
                    )
                else:
                    if hostname in needs_cache_bust:
                        suffix = f'?cachebust{random.randint(100, 1000)}'
                    else:
                        suffix = ''
                    resp = self.session.head(
                        f"{url}{suffix}",
                        headers={"User-Agent": "softwareupdated (unknown version) CFNetwork/808.1.4 Darwin/16.1.0"},
                        verify=False,
                        allow_redirects=True,
                    )
            except requests.ConnectionError:
                print("Warning: retrying connection error")
                time.sleep(1)
                continue
            else:
                break
        else:
            raise Exception(f"Failed to connect to {url}") #pylint: disable=broad-exception-raised

        if hostname in no_head:
            resp.close()

        if not current_status and hostname in stop_remaking_active:
            successful_hit = False
        elif resp.status_code == 200:
            successful_hit = 'unauthorized' not in resp.url and not resp.url.endswith("/docs")
        elif resp.status_code in (400, 401, 403, 404):
            # Dead link
            successful_hit = False
        else:  # Leave it be
            raise Exception(f"Unknown status code: {resp.status_code}") #pylint: disable=broad-exception-raised

        success_map[url] = updated_status = successful_hit

        return updated_status

    def process_reference_link(self, reference_link):
        if isinstance(reference_link, str):
            link = reference_link
            active_status = True
            has_label = False
        else:
            link = reference_link['url']
            has_label = bool(reference_link.get('label'))
            active_status = reference_link['active']
        active_status = self.process_link(link, active_status)
        if active_status and not has_label:
            return link
        response = {
            'url': link,
            'active': active_status
        }
        if has_label:
            response['label'] = reference_link['label']
        return response

    def run(self):
        while not self.file_queue.empty():
            try:
                ios_file = self.file_queue.get(timeout=1)
            except queue.Empty:
                # Uh empty race conditioned, nothing more to process
                break

            data = json.load(ios_file.open())

            orig_data = json.load(ios_file.open())

            if data.get('sources', []) and not self.notes_only:
                data['sources'] = self.process_sources(data['sources'], ios_file.name)

            for key in ['releaseNotes', 'enterpriseNotes', 'securityNotes', 'appLink']:
                if not data.get(key): continue

                if isinstance(data[key], list):
                    for i, link_entry in enumerate(data[key]):
                        data[key][i] = self.process_reference_link(link_entry)
                else:
                    data[key] = self.process_reference_link(data[key])
            for key in data.get('ipd', {}).keys():
                data['ipd'][key] = self.process_reference_link(data['ipd'][key])

            entries = []
            for entry in data.get("createDuplicateEntries", []):
                if entry.get('sources', []) and not self.notes_only:
                    entry['sources'] = self.process_sources(entry['sources'], ios_file.name)

                for key in ['releaseNotes', 'securityNotes']:
                    if not entry.get(key): continue
                    if isinstance(entry[key], list):
                        for i, link_entry in enumerate(entry[key]):
                            entry[key][i] = self.process_reference_link(link_entry)
                    else:
                        entry[key] = self.process_reference_link(entry[key])

                for key in entry.get('ipd', {}).keys():
                    entry['ipd'][key] = self.process_reference_link(entry['ipd'][key])

                entries.append(entry)
            
            if entries:
                data['createDuplicateEntries'] = entries

            if data != orig_data:
                if ios_file.as_posix().startswith('deviceFiles'):
                    json.dump(sort_device_file(None, data), ios_file.open("w", encoding="utf-8", newline="\n"), indent=4, ensure_ascii=False)
                else:
                    json.dump(sort_os_file(None, data), ios_file.open("w", encoding="utf-8", newline="\n"), indent=4, ensure_ascii=False)
            self.print_queue.put(False)


class PrintThread(threading.Thread):
    def __init__(self, print_queue: queue.Queue, total: int, name=None, show_progress_bar=False) -> None:
        self.print_queue: queue.Queue = print_queue
        self.stop_event = threading.Event()
        self.count = 0
        self.total = total
        self.start_time = time.time()
        self.show_progress_bar = show_progress_bar
        super().__init__(name=name)
    
    def show(self, j):
        size = 60
        x = int(size*j/self.total)
        print(f"[{'█'*x}{('.'*(size-x))}] {j}/{self.total}", end='\r', file=sys.stdout, flush=True)

    def run(self):
        while not self.stop_event.is_set():
            try:
                item = self.print_queue.get(block=False)
                if item:
                    print(item)
                else:
                    self.count += 1
                    if self.show_progress_bar:
                        self.show(self.count)
            except queue.Empty:
                pass

    def stop(self):
        if self.show_progress_bar:
            print() # extra print to clear out the progress bar
        self.stop_event.set()


def update_links(files: Collection[Path], use_network=True, active_only=False, notes_only=False, domain_list=None, show_pregress_bar=False, clear_success_map=False, thread_count=16):
    if clear_success_map:
        success_map.clear()
    file_queue = queue.Queue()
    for i in files:
        file_queue.put(i)

    print_queue = queue.Queue()

    start = time.time()

    printer_thread = PrintThread(print_queue, len(files), "Printer Thread", show_pregress_bar)
    printer_thread.start()

    threads = [ProcessFileThread(file_queue, print_queue, use_network, name=f"Thread {i}", active_only=active_only, notes_only=notes_only, domain_list=domain_list) for i in range(min(len(files), thread_count))]
    for thread in threads:
        thread.start()

    for thread in threads:
        thread.join()

    end = time.time()

    # Done checking
    printer_thread.stop()
    printer_thread.join()

    print(f"Processed {len(files)} files in {end-start} seconds")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument('-f', '--folders', nargs='+')
    parser.add_argument('-d', '--domains', nargs='+')
    parser.add_argument('-n', '--notes_only', action='store_true')
    parser.add_argument('-a', '--active_only', action='store_true')
    parser.add_argument('-t', '--thread_count', type=int, default=16)
    args = parser.parse_args()
    file_list = []
    if args.folders:
        for path in args.folders:
            file_list.extend(list(Path(f"{path}").rglob("*.json")))
    else:
        file_list.extend(list(Path("osFiles").rglob("*.json")))
        file_list.extend(list(Path("deviceFiles/Software").rglob("*.json")))

    domain_check_list = []
    if args.domains:
        domain_check_list = args.domains
    
    update_links(file_list, active_only=args.active_only, notes_only=args.notes_only, domain_list=domain_check_list, show_pregress_bar=True, thread_count=args.thread_count)
