# Public repository and GitHub Pages

Repository: [albiangela/pen-plotter-app](https://github.com/albiangela/pen-plotter-app). Site: [Photo / Ink](https://albiangela.github.io/pen-plotter-app/).

The website is static and needs no build step. `.github/workflows/pages.yml` tests the Python engine, AxiDraw job helper, browser adapter, and JavaScript before uploading **only `web/dist/`** and publishing it with GitHub Pages.

For the first publication:

1. Use the app folder from the [setup instructions](../README.md#start-here). Create a public repository and push the contents of that folder to its `main` branch; `web/` and `.github/` should be at the repository root.
2. In **Settings → Pages**, set the source to **GitHub Actions**.
3. Run **Publish GitHub Pages**, or push a new commit to `main`.
4. Open the URL reported by the successful deployment. Project sites normally use `https://OWNER.github.io/REPOSITORY/`.

All app resources use relative paths, including the Python worker and plotting guide, so the project-site subdirectory works. The GitHub navigation link is derived from the deployed `github.io` address. No account tokens, personal images, sample artwork, notebook outputs, or plot-job files belong in this repository. A `.gitignore` excludes common image and export formats.

The site uses the pinned official Pyodide distribution on jsDelivr. Visitors need access to that CDN for the first runtime download. Uploaded photos stay in browser memory. Reloading clears them.

Keep the folder name supplied by your download (`pen-plotter-app-main` for a GitHub ZIP, or `pen-plotter-app` for a Git clone or Windows package). The local folder name does not change the Pages address.

GitHub Pages hosts the studio and guide. For physical AxiDraw control, follow the [local studio setup](../README.md#start-here), then open the studio from your app folder. GitHub Pages does not host Python device services. Publishing this repository does not change the separate earlier ChatGPT Site.

References: [GitHub Pages](https://docs.github.com/en/pages/getting-started-with-github-pages/what-is-github-pages), [custom deployment workflows](https://docs.github.com/en/pages/getting-started-with-github-pages/using-custom-workflows-with-github-pages).
