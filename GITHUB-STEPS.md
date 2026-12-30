# Putting this project on GitHub, step by step

This is the procedure used to publish this project. Follow it to do the same
with another project, or to send later changes to GitHub.

Words used here:

- **Repository** (repo): a project folder that Git keeps a history of.
- **Commit**: one saved step in that history, with a message saying what changed.
- **Push**: send your commits from your computer to GitHub.

## Part A. One-time setup

1. **Create a GitHub account** at https://github.com if you do not have one.
2. **Install Git.**
   - Windows: download from https://git-scm.com/download/win and accept the defaults.
   - Mac: open Terminal and type `git --version`. If Git is missing, the Mac
     offers to install it.
3. **Tell Git who you are.** Open a terminal and type, with your own details:

       git config --global user.name "Your Name"
       git config --global user.email "you@example.com"

   To keep your email address private, use the no-reply address GitHub gives
   you under Settings > Emails.
4. **Install the GitHub CLI** (optional, used in Part B) from
   https://cli.github.com, then sign in once:

       gh auth login

   Choose GitHub.com, HTTPS, and "Login with a web browser".

## Part B. Create the repository and push the code

Open a terminal in the project folder (in VS Code: Terminal > New Terminal).

1. **Turn the folder into a repository.**

       git init -b main

2. **Say which files Git should leave out.** Create a file named `.gitignore`
   containing:

       *.zip
       __pycache__/
       *.pyc
       .DS_Store

3. **Check for secrets.** Look through the files for passwords, API keys or
   private data. Anything pushed to a public repository can be read by anyone.
4. **Stage the files** (choose what goes into the commit), then check the list:

       git add -A
       git status

5. **Commit.**

       git commit -m "Add green mobile phase selector for HPTLC"

6. **Create the repository on GitHub and push**, in one command:

       gh repo create hptlc-green-solvent-tool --private --source . --remote origin --push

   The repository now exists at
   `https://github.com/YOUR-USERNAME/hptlc-green-solvent-tool`.

### The same without the GitHub CLI

1. On https://github.com click **+ > New repository**.
2. Type the name, choose Private or Public, leave every "Add ..." box
   unticked, and click **Create repository**.
3. In the terminal, after steps 1 to 5 above:

       git remote add origin https://github.com/YOUR-USERNAME/hptlc-green-solvent-tool.git
       git push -u origin main

### The same inside VS Code, with no commands

1. Open the folder in VS Code.
2. Click the **Source Control** icon in the left bar (three dots joined by lines).
3. Click **Publish to GitHub**. Sign in when asked, then choose a private or
   public repository.
4. VS Code creates the repository, commits the files and pushes them.

## Part C. Send a later change to GitHub

Do this every time you change the code.

In a terminal:

    git status                         # see what changed
    git add -A                         # stage the changes
    git commit -m "Say what changed"   # commit
    git push                           # send to GitHub

In VS Code:

1. Click the **Source Control** icon. Changed files are listed.
2. Type a message in the box at the top.
3. Click **Commit**, then **Sync Changes**.

## Part D. Publish it: public repository and live web page

1. **Make the repository public.** On the repository page go to
   **Settings > General**, scroll to **Danger Zone**, click **Change
   visibility > Change to public** and confirm. Or in a terminal:

       gh repo edit --visibility public --accept-visibility-change-consequences

2. **Turn on GitHub Pages**, which serves `index.html` as a web page. Go to
   **Settings > Pages**. Under **Build and deployment** choose **Deploy from a
   branch**, pick branch **main** and folder **/ (root)**, and click **Save**.
3. **Wait about a minute**, then open

       https://YOUR-USERNAME.github.io/hptlc-green-solvent-tool/

   Every later push to `main` updates the page.

## Part E. Check that the tests pass

The file `.github/workflows/tests.yml` tells GitHub to run the tests after
every push.

1. Open the **Actions** tab of the repository.
2. A green tick next to the latest commit means every test passed. A red cross
   means one failed: click it to read which.

To run the same tests on your own computer first:

    python -m unittest discover -s tests -v

## Part F. If something goes wrong

| What you see | What to do |
| --- | --- |
| `fatal: not a git repository` | You are in the wrong folder, or step B1 has not been run. |
| `Author identity unknown` | Run the two `git config` commands in Part A, step 3. |
| `remote origin already exists` | The link is already set. Go straight to `git push -u origin main`. |
| `Updates were rejected` | GitHub has commits you do not have. Run `git pull --rebase`, then `git push`. |
| `Authentication failed` | Run `gh auth login` again, or sign in when VS Code asks. |
| The web page shows 404 | Pages needs a minute after the first push, a public repository, and a file named exactly `index.html` in the top folder. |
| You committed a password | Change the password at once. Removing it from the files does not remove it from the history. |
