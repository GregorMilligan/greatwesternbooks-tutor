# Great Books Tutor website

A chat page on your domain that talks to your Foundry agent. The page is plain HTML. A small Python function sits behind it and holds the Azure sign-in details, so visitors never see them.

```
frontend/index.html               the home page (greatwesternbooks.ai)
frontend/tutor/index.html         the chat page (/tutor/)
frontend/about/index.html         the About page
frontend/assets/site.css          shared styles, matched to gregormilligan.com
frontend/robots.txt, sitemap.xml  for Google and Bing
frontend/staticwebapp.config.json  tells Azure to run the Python function
api/chat/__init__.py              receives a question, asks your agent, returns the answer
```

Everything runs on **Azure Static Web Apps, Free plan**. That plan costs nothing. You pay only for the agent's tokens, as now.

## Step 1. Put the files on GitHub (5 minutes)

1. On github.com, create a new **private** repository, for example `greatbooks-website`.
2. Click **Add file > Upload files**, and drag in the `frontend` and `api` folders and this README. Commit.

## Step 2. Create the Static Web App (5 minutes)

1. In portal.azure.com, click **Create a resource**, search for **Static Web App**, then click **Create**.
2. Fill in:
   - Resource group: the one your Foundry project is in
   - Name: `greatbooks-tutor`
   - Plan type: **Free**
   - Source: **GitHub**. Sign in, then pick your repository and the `main` branch.
   - Build presets: **Custom**
   - App location: `/frontend`
   - Api location: `/api`
   - Output location: leave empty
3. Click **Review + create**, then **Create**. Azure adds a GitHub Action to your repository and publishes the site in about 3 minutes. You can watch it under the repository's **Actions** tab.

## Step 3. Let the website use your agent (10 minutes)

The website needs its own sign-in to Foundry.

1. In portal.azure.com, open **Microsoft Entra ID**, then **App registrations**, then **New registration**. Name it `greatbooks-website` and click **Register**.
2. On its page, copy the **Application (client) ID** and the **Directory (tenant) ID**.
3. Go to **Certificates & secrets**, then **New client secret**. Choose 24 months and copy the **Value** now, because it is shown only once.
4. Open your **Foundry resource** in portal.azure.com (the resource, not the project). Go to **Access control (IAM)**, then **Add role assignment**. Choose the role **Azure AI User**, select `greatbooks-website` as the member, and save.

## Step 4. Tell the website where your agent is (5 minutes)

In your Static Web App, open **Settings > Environment variables**. Add these five, then click **Apply**:

| Name | Value |
| --- | --- |
| `FOUNDRY_PROJECT_ENDPOINT` | From your Foundry project's overview page. It looks like `https://<name>.services.ai.azure.com/api/projects/<project>` |
| `FOUNDRY_AGENT_NAME` | Your agent's name, exactly as shown in Foundry |
| `AZURE_TENANT_ID` | The Directory (tenant) ID from step 3 |
| `AZURE_CLIENT_ID` | The Application (client) ID from step 3 |
| `AZURE_CLIENT_SECRET` | The secret Value from step 3 |

## Step 5. Try it

Open the URL on the Static Web App's **Overview** page (`https://<something>.azurestaticapps.net`) and ask a question. If you see "the tutor couldn't answer", the most likely causes are a mistyped value in step 4, or a role from step 3 that hasn't taken effect yet. Roles can take up to 10 minutes.

## Step 6. Use your own domain

1. In the Static Web App, open **Custom domains**, then **Add**, then **Custom domain on other DNS**.
2. Enter a subdomain such as `tutor.yourdomain.com`. A subdomain is simpler than the bare domain.
3. Azure shows a **CNAME** record. Add it at the company where you bought the domain, then click **Validate**. Azure sets up HTTPS for you.

## Step 7. Serve the home page on the main domain

The home page, the About page and the tutor are all in this one Static Web App. The Free plan allows two custom domains, so it can answer on both `greatwesternbooks.ai` and `tutor.greatwesternbooks.ai`. Visitors to the `tutor.` address go straight to the chat.

1. In the Static Web App, open **Custom domains**, then **Add**, then **Custom domain on other DNS**, and enter `greatwesternbooks.ai`.
2. Azure asks you to prove you own it with a **TXT** record. In Cloudflare, add that TXT record, then click **Validate**. It can take a few minutes.
3. In Cloudflare, remove the records that point the bare domain at GitHub Pages, and add a **CNAME** with name `@` and the target `<something>.azurestaticapps.net` from the Overview page. Cloudflare flattens it for the bare domain. Set it to **DNS only** (grey cloud).
4. Optional: add `www` as a CNAME to the same target.

Then add the site to Google Search Console and Bing Webmaster Tools, and submit `https://greatwesternbooks.ai/sitemap.xml`.

## Step 8. Keep usage limits across restarts (5 minutes)

Each visitor can ask 20 questions an hour and 60 a day. The API keeps count in a small table in an Azure storage account, so the limits hold even when Azure restarts the API or runs more than one copy of it. Without this step the limits still work, but they reset now and then. It costs well under a penny a month.

1. In portal.azure.com, search for **Storage accounts**, then click **Create**.
2. Choose the same subscription and resource group as the Static Web App. Give it a name such as `greatbooksdata` (lowercase letters and numbers only). For **Redundancy**, choose **Locally-redundant storage (LRS)**, the cheapest. Click **Review + create**, then **Create**.
3. When it's ready, open the storage account. Go to **Security + networking > Access keys**, click **Show** next to the first **Connection string**, and copy it.
4. In your Static Web App, open **Settings > Environment variables**. Add `RATE_LIMIT_STORAGE` with the connection string as its value, then click **Apply**.

That's all. The API creates its table, `visitorlimits`, the first time someone asks a question. Visitors who reach a limit see a friendly message saying when they can ask again.

## Good to know

- **Busy errors.** If visitors see "the tutor is busy", raise the tokens-per-minute limit on the `gpt-5-mini` deployment in Foundry, under **Models + endpoints**.
- **Usage limits.** Each visitor can ask 20 questions an hour and 60 a day, and no more than 6 in a single minute. To change these, add `MAX_MESSAGES_PER_HOUR`, `MAX_MESSAGES_PER_DAY` or `MAX_MESSAGES_PER_MINUTE` as environment variables, as in step 4. Visitors are told apart by their internet address. The table stores only a scrambled code for each address, never the address itself.
- **Updating the site.** Edit the files on GitHub, and the site redeploys by itself.
- **The secret expires.** Make a new one before the 24 months are up and replace `AZURE_CLIENT_SECRET`.
- **Spending.** Keep a budget alert on your Azure subscription.
