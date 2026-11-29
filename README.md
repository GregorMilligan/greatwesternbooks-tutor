# Great Books Tutor website

A chat page on your domain that talks to your Foundry agent. The page is plain HTML. A small Python function sits behind it and holds the Azure sign-in details, so visitors never see them.

```
frontend/index.html               the chat page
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

## Good to know

- **Busy errors.** If visitors see "the tutor is busy", raise the tokens-per-minute limit on the `gpt-5-mini` deployment in Foundry, under **Models + endpoints**.
- **Usage limits.** Each visitor can send 6 messages a minute and 60 a day. To change this, add `MAX_MESSAGES_PER_MINUTE` or `MAX_MESSAGES_PER_DAY` in step 4.
- **Updating the site.** Edit the files on GitHub, and the site redeploys by itself.
- **The secret expires.** Make a new one before the 24 months are up and replace `AZURE_CLIENT_SECRET`.
- **Spending.** Keep a budget alert on your Azure subscription.
