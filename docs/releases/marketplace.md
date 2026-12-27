# Publish Open HVAC in the Home Assistant Marketplace

The [Marketplace](https://contributors.home-assistant.io/marketplace/) is part of Home Assistant from 2026.11 on and replaces HACS there. It reads the same `hacs.json`, so HACS installs the same repository in older versions.

It supports [one integration per repository](https://contributors.home-assistant.io/marketplace/reference/repository-structure/), needs all of its files there and offers the newest release of the repository. This repository has three integrations, adds the drivers of `open_hvac` when it is packaged, and also has releases for single controllers. A second repository, [open-hvac-home-assistant](https://github.com/artepe/open-hvac-home-assistant), therefore holds the finished integration. Development, guides and issues stay here. Nobody edits the other repository by hand.

[build_marketplace.py](../../tools/release/build_marketplace.py) writes its files: the integration as in the Home Assistant ZIP, and the contents of [tools/release/marketplace](../../tools/release/marketplace).

## Every release

1. Publish the `home-assistant-v…` release here first, as before.
2. In the other repository, open **Actions → Publish → Run workflow** and enter the version, for example `1.1.0`.

The workflow reads this public repository at the release tag, builds the integration and makes a release with the same version. It needs no keys. It cannot change the files under `.github`. When they change, write them by hand from a checkout of this repository:

```sh
git clone https://github.com/artepe/open-hvac-home-assistant.git ../open-hvac-home-assistant
python tools/release/build_marketplace.py ../open-hvac-home-assistant
```

Then commit and push the files there, and check that the **Validate** workflow passes.

## Before the first release

The repository must be public, with a description, topics and issues turned on. A template sends reporters to this repository. After the first release, add the installation steps for the Marketplace to [HOME_ASSISTANT.md](../HOME_ASSISTANT.md) and [GETTING_STARTED.md](../GETTING_STARTED.md).

## Supported Home Assistant versions

`hacs.json` has the oldest version that can install the integration. It is 2026.3.0, the oldest one where `check_ha.py` has been run.

The manifest lists `pyserial`. Home Assistant has it by itself from 2026.11 on, and its validation tool hassfest then rejects the line. Older versions need it, so CI leaves only that line out of the check. The requirement has no exact version, because that could prevent Home Assistant from updating its own. When the oldest supported version is 2026.11, remove the line and the exception.

`categories` and `connectivity` in the manifest are for the filters of the Marketplace. Older versions ignore them.

## The catalog

Users add the repository from a link, which needs a GitHub account connected to Home Assistant. The catalog, where everybody finds an integration by searching, [requires a license that the Open Source Initiative has approved](https://contributors.home-assistant.io/marketplace/guides/catalog/). The Open-HVAC Noncommercial License is not one, so the integration cannot be added to the catalog under the current license. The validation in the other repository leaves out only this check. The catalog also requires a hassfest run without errors.
