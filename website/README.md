# OneClick Organizer — Landing Page (Axon Labs)

A zero-dependency static landing page ready to host **free of cost** on **Cloudflare Pages**, **GitHub Pages**, or **Netlify**.

## Free Hosting Options (pick any — all \$0/month)

### Option 1: Netlify Drop *(Fastest — 30 seconds, no Git required)*
1. Go to [app.netlify.com/drop](https://app.netlify.com/drop).
2. Drag and drop this entire `website` folder into the browser.
3. Done — you immediately get a live `https://...netlify.app` link!

### Option 2: Cloudflare Pages *(Best speed & unlimited bandwidth)*
1. Go to [pages.cloudflare.com](https://pages.cloudflare.com) → **Create project → Upload assets** (or connect GitHub).
2. Upload the `website` folder.
3. Get a free `https://oneclick-organizer.pages.dev` URL (and connect your own domain later for free).

### Option 3: GitHub Pages
1. Push the contents of `website/` to a GitHub repo (e.g., `axonlabs-oneclick`).
2. Go to **Settings → Pages → Deploy from branch (`main`, root)**.
3. Live at `https://<username>.github.io/axonlabs-oneclick/`.

## Collecting Real Waitlist Emails for Free
1. Create a free form at [formspree.io](https://formspree.io) or [web3forms.com](https://web3forms.com).
2. Copy your form endpoint URL.
3. In `index.html`, paste it into:
   ```html
   <form class="waitlist-form" id="waitlist-form" data-endpoint="YOUR_FORM_URL" novalidate>
   ```
4. Re-upload the `website` folder. All signups arrive straight in your inbox!
