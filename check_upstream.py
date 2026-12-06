"""Report upstream stable releases without changing Git or the deployment."""

import json
from pathlib import Path
from urllib.request import Request, urlopen


def main():
    current = json.loads(Path(__file__).with_name("RELEASE.json").read_text())[
        "upstream_release"
    ]
    request = Request(
        "https://api.github.com/repos/mataroablog/mataroa/releases/latest",
        headers={
            "Accept": "application/vnd.github+json",
            "User-Agent": "mataroa-selfhost-update-check",
        },
    )
    with urlopen(request, timeout=20) as response:
        latest = json.load(response)
    tag = latest["tag_name"]
    print(f"Maintained base: {current}")
    print(f"Latest upstream stable release: {tag}")
    print(latest["html_url"])
    print(
        "No newer stable release reported."
        if tag == current
        else "Different upstream release available: review release notes before updating."
    )
    print("No code or deployment was changed.")


if __name__ == "__main__":
    main()
