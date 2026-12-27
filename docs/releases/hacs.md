# Publish Open HVAC through HACS

HACS supports [one integration per repository](https://hacs.xyz/docs/publish/integration) and needs all of its files there. This repository has three integrations, and the drivers of `open_hvac` are added when it is packaged. A second repository, `artepe/open-hvac-home-assistant`, therefore holds the finished integration. Development, guides and issues stay here. Nobody edits the other repository by hand.

[build_hacs.py](../../tools/release/build_hacs.py) writes its files: the integration as in the Home Assistant ZIP, and the contents of [tools/release/hacs](../../tools/release/hacs).

## Once

1. On GitHub, create a public repository named `open-hvac-home-assistant` without any files. Give it a description and the topics `home-assistant`, `hacs`, `integration`, `ouman` and `hvac`. Leave issues on, because HACS checks that. A template sends reporters to this repository.
2. From a checkout of the `home-assistant-v…` release tag that you want to publish, write the first contents:

   ```sh
   git clone https://github.com/artepe/open-hvac-home-assistant.git ../open-hvac-home-assistant
   python tools/release/build_hacs.py ../open-hvac-home-assistant
   cd ../open-hvac-home-assistant
   git add -A
   git commit -m "Open HVAC 1.1.0"
   git push
   gh release create 1.1.0 --title "Open HVAC 1.1.0" --notes "First release for HACS"
   ```

3. Check that the **Validate** workflow passes there.
4. Add the installation steps for HACS to [HOME_ASSISTANT.md](../HOME_ASSISTANT.md) and [GETTING_STARTED.md](../GETTING_STARTED.md).

## Every release

1. Publish the `home-assistant-v…` release here first, as before.
2. In the other repository, open **Actions → Publish → Run workflow** and enter the version, for example `1.1.0`.

The workflow reads this public repository at the release tag, builds and validates the integration, and makes a release with the same version. It needs no keys. It cannot change the files under `.github`, so run `build_hacs.py` by hand when they change.

## The default list of HACS

Users add the repository to HACS as a custom repository. The default list, where everybody finds an integration by searching, [requires a license that the Open Source Initiative has approved](https://hacs.xyz/docs/publish/include). The Open-HVAC Noncommercial License is not one, so the integration cannot be added to that list under the current license.
