# Publish Open HVAC to Home Assistant Marketplace

The [Marketplace repository](https://github.com/artepe/open-hvac-marketplace) holds one complete integration, including the shared drivers. [Open-HVAC](https://github.com/artepe/Open-HVAC) holds the source code, detailed guides and tests. The Marketplace manifest links to the distribution README and its [issue tracker](https://github.com/artepe/open-hvac-marketplace/issues). [The Marketplace and HACS share a catalog](https://contributors.home-assistant.io/marketplace/how-it-works/).

## Build a candidate

1. Set the integration version in [manifest.json](../../custom_components/open_hvac/manifest.json) and the `home-assistant` entry of [build_releases.py](../../tools/release/build_releases.py). Update the [changelog](../../CHANGELOG.md). Check the contents of [the template](../../tools/release/hacs) and run the [project tests](../../CONTRIBUTING.md).
2. Start from the tested source revision. In the source repository, build into a clean checkout of the distribution repository. Replace `1.2.0` below with your version.

   ```sh
   git clone https://github.com/artepe/open-hvac-marketplace.git ../open-hvac-marketplace
   python3 tools/release/build_hacs.py ../open-hvac-marketplace --version 1.2.0
   git -C ../open-hvac-marketplace status --short
   ```

3. Review the entire change including the bundled drivers, translations, brand assets, workflows and repository links. The builder replaces `custom_components/open_hvac` and writes the template files and license. Remove any obsolete template files explicitly. Keep site data and local captures out of both repositories.
4. Commit on the distribution repository's `main` branch and push. Record the source revision in the commit or release notes. The [Validate workflow](https://github.com/artepe/open-hvac-marketplace/actions/workflows/validate.yml) runs HACS and hassfest against the actual distribution with every check enabled.

## Release and verify

1. After both checks pass, run [Publish](https://github.com/artepe/open-hvac-marketplace/actions/workflows/publish.yml) on `main` with the manifest version. The workflow revalidates the revision and creates a GitHub **release** at that exact commit. For custom release notes, use `gh release create` with `--target` set to the passing commit instead.
2. Download the published source ZIP. Run the following in the [Home Assistant test environment](../../CONTRIBUTING.md) used by CI. This exercises the Marketplace archive reader, manifest checks and extraction before booting Core on simulated equipment.

   ```sh
   mkdir -p dist
   curl -fL https://github.com/artepe/open-hvac-marketplace/archive/refs/tags/1.2.0.zip -o dist/marketplace.zip
   python tools/release/check_ha.py --marketplace dist/marketplace.zip
   ```

3. Confirm that the [Marketplace link](https://my.home-assistant.io/redirect/marketplace_repository/?owner=artepe&repository=open-hvac-marketplace&category=integration) resolves. The [installation guide](../HOME_ASSISTANT.md#marketplace) covers adding the repository from a link. The [default catalog](https://contributors.home-assistant.io/marketplace/guides/catalog/) is reviewed separately. A new version of an existing listing does not require another catalog request.

## Compatibility

The Marketplace package targets Home Assistant 2026.11 or later. These versions include `pyserial` in Core. The manual ZIP builder adds `pyserial>=3.5` to the manifest for older Home Assistant versions. [Packaging tests](../../tests/test_hacs.py) check that only the dependency and support links differ between the two integration manifests and that all other integration files match. The independent Service Desk ZIP, PDF guides and desktop relay are outside the Marketplace installation.
