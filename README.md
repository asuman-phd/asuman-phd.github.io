# ashishsuman.org

The personal website of Ashish Suman, laid out as an atlas sheet. It is a static site:
`build.py` turns the files in `content/` into plain HTML in `_site/`, and GitHub Pages
serves it.

## Updating the site (the everyday routine)

Everything the site says lives in `content/`. You never edit HTML.

| To change | Edit |
|---|---|
| Headline, introduction, status line, links, menu, featured projects, the background list, tools, contact topics | `content/site.yml` |
| Jobs, education, awards, schools, teaching, tools, languages | `content/cv.yml` |
| Publications (`site: false` keeps an item on the academic CV only) | `content/publications.yml` |
| A project, or add one | `content/projects/<name>.md` (copy an existing one) |
| Research page text | `content/research.yml` |
| A field note | `content/notes/<name>.md`; set `status: published` to show it |

Then, in a terminal in this folder:

```
uv run build.py --serve          # preview at http://localhost:8000 (Ctrl+C to stop)
uv run build.py --pdf --check    # reprint both CVs and run the quality gate
```

Commit and push. GitHub rebuilds and publishes the site in about a minute.

**When something changes:** add the publication or project, update the introduction in
`content/site.yml` if your position changes, and run `--pdf --check`.

## Contact form

GitHub Pages cannot send email, so the form on `/contact/` hands messages to
[Web3Forms](https://web3forms.com) (free: 250 messages a month; nothing is stored on this site).
To switch it on:

1. On web3forms.com, enter `asuman.phd@gmail.com` under "Create your Access Key". The key
   arrives by email.
2. Paste it into `content/site.yml` as `contact: form_key: "..."` (the key is meant to be
   public), then build, check, commit and push.

Until a key is set, the form opens the visitor's own email app with the message filled in.
Topics are listed in `content/site.yml` (`contact: topics`); links such as
`/contact/?topic=research` preselect one, and the gate fails on a topic that does not exist.

## The quality gate

`uv run build.py --check` fails, and GitHub refuses to publish, if:

- an internal link is broken, a page lacks a title, a description or exactly one `<h1>`,
  or an image lacks alt text;
- a page shows a map without the boundary credit line;
- a phone number, placeholder text, an unhedged "the first" claim or trend wording
  ("accelerated", "slowed") appears;
- the home page's first load exceeds 1.5 MB;
- the CV PDFs are older than the content they are printed from.

## Maps

| File | Made by | Run with |
|---|---|---|
| `static/maps/india.json` (outline and states, India Albers, km) | `tools/make_india.py`, from the PhD project's Survey of India-derived layers | phd2 environment |
| `static/maps/hero/*.png` (GISA year codes) and `*_2021.webp` | `tools/make_hero.py`, Earth Engine project `ashish-phd` | phd2 environment |
| Portraits, favicons (`favicon.ico` is copied to the site root), `og.jpg` | `tools/make_icons.py`, from `../docs/Ashish-Face.jpg` (the source photo stays outside this repository; metadata is stripped) | phd2 environment |
| Project thumbnails `static/img/thumbs/*.webp` (GISA-new and ESA WorldCover 2021 around Bengaluru) and the share card `og.jpg` | `tools/make_visuals.py thumbs` (Earth Engine) and `og` (local; uses the published portrait, since the original photo is no longer kept) | phd2 environment |

The opening map and the urban thumbnail use only the public GISA-new product (Ren et al. 2025,
CC BY 4.0), and the greenspace thumbnail ESA WorldCover 2021 (CC BY 4.0), never thesis results. Every page with a map carries the credit line "Boundaries derived from Survey of India 2011
village-level boundaries." No third-party basemap is used anywhere, so no outside source draws
India's boundary on this site.

## Publishing for the first time

1. Create a **public** repository `asuman-phd.github.io` on GitHub (free Pages needs a public
   repository, and its whole history is public: never commit drafts, unpublished results or
   personal documents).
2. In this folder: `git init`, `git add .`, `git commit`, then add the remote and push to `main`.
3. Repository Settings > Pages > Source: **GitHub Actions**. The site appears at
   `https://asuman-phd.github.io`.
4. Check it there. Then point the domain: Settings > Pages > Custom domain:
   `www.ashishsuman.org`, and at your domain registrar replace the Google Sites records with:
   - `www` CNAME `asuman-phd.github.io`
   - apex `ashishsuman.org` A records `185.199.108.153`, `185.199.109.153`, `185.199.110.153`,
     `185.199.111.153`
   Then tick **Enforce HTTPS** once GitHub offers it. Keep the Google Site until the new one
   is live on the domain.
5. Update the homepage link on Google Scholar, ORCID (add it as a website) and LinkedIn.

## Design

- **Editorial:** white and warm-grey bands, one accent colour (deep teal-green), small-capital
  section labels over hairline rules, flat cards that lead with a picture, a dark footer. No
  boxed frame, no shadows or gradients.
- **Pictures are maps:** every project card shows a map: GISA-new or ESA WorldCover for the
  PhD projects, a map of India with the project's states for the others, a journal-cover tile
  for a paper. The opening map is set as a figure, with the cities as text tabs.
- **Few pages, little text:** Research, Projects, Publications, Notes, CV and Contact. The CVs
  carry the full record; the site carries the shortest true account of it.
- **Colour:** topic colours follow map convention (red built-up, green vegetation, blue
  environment, ochre practice). Both themes pass WCAG AA contrast for text (worst pair 5.2:1).
- **Type:** Source Serif 4 for headings, IBM Plex Sans for text, IBM Plex Mono for years and
  data; typographic apostrophes are set by `build.py`. Fonts are self-hosted (SIL Open Font
  Licence); no tracking or cookies.
- Works without JavaScript; respects reduced motion; light and dark themes.
