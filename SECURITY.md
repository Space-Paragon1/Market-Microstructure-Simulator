# Security policy

## Supported versions

Security fixes go into the latest release. Before 1.0.0, only the latest minor
release is supported; from 1.0.0, the latest minor release of the current major
version.

## Reporting a vulnerability

Please do not report security problems in a public issue, pull request or
discussion.

Report them privately through GitHub's private vulnerability reporting:
open the repository's [Security tab](https://github.com/Space-Paragon1/Market-Microstructure-Simulator/security)
and choose **Report a vulnerability**, or go directly to
[the report form](https://github.com/Space-Paragon1/Market-Microstructure-Simulator/security/advisories/new).
Only the maintainer can see the report.

Include what you can of:

- the affected version, and how you installed it (PyPI, a checkout, the
  compiled build);
- what the problem is and what an attacker could do with it;
- the steps or a small script that reproduce it.

You can expect an acknowledgement within a week. Once the problem is
confirmed, a fix is released as soon as practical, and the advisory is
published with it, crediting you unless you prefer otherwise.

## Scope

microbook is a research library: it runs simulations locally and does not
connect to any market. Reports are most useful about:

- the package itself, including the files it reads (`microbook.replay` parses
  LOBSTER CSV files, which may come from untrusted sources);
- the release workflow and the published packages;
- the browser demo on GitHub Pages.

Wrong simulation results are bugs rather than vulnerabilities; please report
them in a [public issue](https://github.com/Space-Paragon1/Market-Microstructure-Simulator/issues).
