# The website

Three static pages and a folder of images. No build step, no framework, no
server-side anything — copy the folder to a host and it works.

```
site/
  index.html          the client page: what LedgerIQ is, and the five gates
  download.html       the installer, and what to do with it
  engineering.html    the longer technical argument, for a reader who wants it
  img/*.webp          screenshots of the application, 1920px
  releases/           put the built installer here
```

## Putting the installer where the page expects it

`download.html` links to `releases/LedgerIQ-<version>-setup.exe`. Build it and
copy it across:

```bash
cd desktop
npm run dist
cp "release/LedgerIQ-0.1.0-setup.exe" ../site/releases/
```

If the version changes, update the filename and the stated size in the
`.file` block near the top of `download.html`. Two strings, deliberately: a
download button that lies about what it is handing you is worse than one that
needs editing.

## Hosting

Any static host will do, because there is nothing dynamic to run.

- **GitHub Pages** — push the repository, set Pages to serve `/site`.
- **Netlify or Cloudflare Pages** — point at the repo, publish directory `site`,
  no build command.
- **A university web space or plain Apache/nginx** — copy the folder in.

Two things to check on whichever host you pick:

1. **Large file support.** The installer is ~180 MB. GitHub Pages allows it but
   the repository gets heavy; a release asset or object storage is kinder. If
   you host the file elsewhere, change the `href` on the download button and
   leave the rest of the page alone.
2. **MIME type for `.exe`.** Most hosts send `application/octet-stream`
   already. If a browser tries to *display* the installer rather than save it,
   that is the setting to fix.

## What the site deliberately does not do

There is no sign-up, no account, and no session that carries from the web into
the application. The site hands over a file; everything after that happens on
the user's machine. That is the product's central claim, so the website is
built not to undermine it — no analytics that follow a visitor into a trial, no
"connect your accounting system" step, nothing that would need a server holding
client data.

If a firm later wants a licence request form, that is the one piece that needs a
backend, and it should collect a company name and an email address and nothing
else.
