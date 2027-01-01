# Docs site

This folder holds the configuration of the FoaMES documentation site at [docs.foames.ai](https://docs.foames.ai/). The pages themselves live in [`docs/wiki`](../wiki/), which also feeds the GitHub wiki, so each page is written once.

| File | What it does |
| --- | --- |
| `zensical.toml` | Site name, theme, colours, search and features for [Zensical](https://zensical.org/) (MIT licensed). The navigation is added from `docs/wiki/_Sidebar.md` at build time. |
| `assets/foames.css` | The site colours, and the swap to the dark-mode logo. |
| `assets/brand/` | The FoaMES mark for light and dark headers and the SVG favicon, which follows the browser's light or dark setting. |
| `root/` | Files served from the site root: `favicon.ico` and `apple-touch-icon.png`. |
| `requirements.txt` | Zensical and its dependencies, pinned and locked with hashes for the CI runner. |

`.github/scripts/build_docs_site.py` copies the wiki pages into `docs/site/_build/docs`, gives each page a folder by kind (`tutorials/`, `how-to/`, `reference/`, `explanation/`), rewrites wiki links into relative links, adds a title to pages that have none, and writes `docs/site/_build/zensical.toml` with the navigation. The `Docs site` workflow builds every pull request that touches these files in strict mode, so a broken link or anchor fails the check, and publishes `main` to GitHub Pages.

## Preview the site

```bash
python -m pip install zensical==0.1.8   # the version locked in requirements.txt
python .github/scripts/build_docs_site.py
zensical serve -f docs/site/_build/zensical.toml    # http://localhost:8000
```

Run the build script again after editing a page; `docs/site/_build/` is ignored by git.

## Publishing

The workflow deploys with GitHub Pages. The repository's Pages settings use **GitHub Actions** as the source and `docs.foames.ai` as the custom domain, with HTTPS enforced. DNS for `docs.foames.ai` is a `CNAME` record pointing at `clr-technologies-inc.github.io`.
