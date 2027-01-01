# Wiki and docs site source

This folder is the source of the [FoaMES GitHub wiki](https://github.com/CLR-Technologies-Inc/foames/wiki) and of the documentation site at [docs.foames.ai](https://docs.foames.ai/). The `Wiki sync` workflow (`.github/workflows/wiki.yml`) copies every page here except this README to the wiki whenever it changes on `main`, so edit the pages here, through a pull request, rather than on the wiki itself. Edits made directly on the wiki are overwritten by the next sync.

The `Docs site` workflow (`.github/workflows/docs-site.yml`) builds the same pages into the documentation site and publishes it from `main`. Pages get a folder by kind and a short address there (`How-to-Connect-ERPNext` is served at `/how-to/connect-erpnext/`), wiki links are rewritten, and the navigation follows `_Sidebar.md`. Links in a pull request are checked by the same workflow, so a link to a page that does not exist fails the build. How to preview the site: [docs/site/README.md](../site/README.md).

The pages follow [Diátaxis](https://diataxis.fr/): `Tutorial-*` pages teach, `How-to-*` pages solve a task, `Reference-*` pages describe, and `Explanation-*` pages discuss why. `_Sidebar.md` and `_Footer.md` appear on every wiki page. Links between pages use the page name without `.md`, as the wiki expects.

`Reference-DocTypes.md` and `Reference-Settings.md` were generated from the DocType JSON files; regenerate or update them when a DocType changes. Describe only what is on `main`; features still in review go on `Upcoming-features.md`.
