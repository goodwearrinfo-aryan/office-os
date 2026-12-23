# GitLab as the main home, GitHub as a synced copy

GitLab is where this repository lives and is shown. GitHub keeps an identical
copy so automated work that only reaches GitHub can carry on. The
`gitlab-sync` workflow keeps the two in step:

- on every push to GitHub, and once an hour, it copies new commits, branches
  and tags to GitLab;
- if a branch has new commits only on GitLab, the hourly run copies them back
  to GitHub (set the Actions variable `GITLAB_SYNC_BACK` to `0` to stop that);
- it only ever moves a branch forward. It never force-pushes and never deletes,
  so nothing done on either side is lost;
- if the same branch gets different new commits on both sides, it leaves both
  alone and the run fails with the branch name. Merge the two by hand, push,
  and the next run is green again.

`.gitlab-ci.yml` runs the tests and scans on GitLab for the default branch,
merge requests, tags and manual runs.

## One-time setup

1. **Create the GitLab project.** On gitlab.com: New project, Create blank
   project, name `office-os`, visibility **Private**, and **untick "Initialize
   repository with a README"** (a README commit there would clash with GitHub's
   history).
2. **Make a project access token.** In that project: Settings > Access tokens >
   Add new token. Name `github-sync`, role **Maintainer** (needed to push to
   the protected default branch), scope **write_repository** only, and an
   expiry date you'll remember to renew.
3. **Give it to GitHub.** In this GitHub repository: Settings > Secrets and
   variables > Actions.
   - Secrets tab, New repository secret: `GITLAB_TOKEN` = the token.
   - Variables tab, New repository variable: `GITLAB_URL` =
     `https://gitlab.com/<your-gitlab-username>/office-os.git`.
4. **Make sure Actions can run.** Settings > Actions > General > Actions
   permissions: allow actions (at least GitHub's own and the ones this repo
   uses). Without this the sync never starts.
5. **Run the first sync.** Actions tab > gitlab-sync > Run workflow. When it
   finishes, GitLab's Code > Branches should list the same branches as GitHub.
GitLab names its first branch main. After the first sync, open **Settings > Repository > Branch defaults** and pick `agent/github-admin/github-repo-1794861049-001` so GitLab opens on the same branch GitHub does.
6. **CI on GitLab.** GitLab may ask you to verify your account before its
   shared runners run pipelines. After that, Build > Pipelines > Run pipeline
   on the default branch runs `.gitlab-ci.yml`.

## Keeping the GitHub copy private

Making the GitHub repository private is in GitHub: Settings > General > Danger
Zone > Change repository visibility. Nothing in this setup changes it.

## Renewing the token

When the token nears its expiry, make a new one the same way and replace the
`GITLAB_TOKEN` secret. Until then the sync fails with an authentication error
and nothing else changes.
