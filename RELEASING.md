# Releasing

Releases go to [PyPI](https://pypi.org/project/ictdesigntools/) through GitHub Actions with
[trusted publishing](https://docs.pypi.org/trusted-publishers/): GitHub proves to PyPI which
workflow is running, so no PyPI token is ever created or stored.

## One-time setup (maintainer)

1. **PyPI account:** sign in at pypi.org with two-factor authentication on.
2. **Pending publisher:** PyPI → *Your account* → *Publishing* → *Add a new pending publisher*
   (GitHub tab):
   - PyPI project name: `ictdesigntools`
   - Owner: `eronlloyd` · Repository: `ictdesigntools`
   - Workflow name: `release.yml` · Environment name: `pypi`

   A pending publisher reserves the name for this workflow until its first upload creates the
   project.
3. **GitHub environment:** repository *Settings* → *Environments* → *New environment* `pypi`:
   - *Required reviewers*: yourself, so every publish waits for your approval.
   - *Deployment branches and tags*: *Selected*, add the tag rule `v*`.
4. **Tag protection:** *Settings* → *Rules* → *Rulesets* → new tag ruleset for `v*` that
   restricts creation, update and deletion to you.

## Each release

1. Update `version` in `pyproject.toml` and `__version__` in `src/ictdesigntools/__init__.py`
   (`tests/test_version.py` fails if they differ),
   and the changelog; merge to `main`.
   For a minor version, which ends a milestone, add its post to the docs blog and update the
   roadmap (see *Milestone posts* in `docs/contributing.md`).
2. Tag the merge commit and push the tag: `git tag v0.0.1 && git push origin v0.0.1`.
3. The *Release* workflow builds, tests and checks the package, then waits.
4. Approve the *pypi* deployment in the run's page. The package is uploaded with attestations.
5. Check https://pypi.org/project/ictdesigntools/ and install it in a fresh environment.

A version can never be re-uploaded to PyPI, only yanked, so a bad release is fixed with a new
version.
