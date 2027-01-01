# Django EasyMCP
<!-- impeccable:product-schema 1 -->

## Platform

web

## Users

Django developers adding a small set of MCP tools to an existing project. Some already have Django REST Framework views and authentication. Others start from Python functions and Django accounts.

## Product purpose

Expose selected operations with a decorator and a Django URL. Support standalone functions, existing DRF operations with their permission checks, and an optional OAuth provider. Keep the base installation small.

## Documentation

The public manual is static HTML on GitHub Pages. Examples and API references use English, like the existing README and guides. The library and the website share one public repository. GitHub Actions publishes the manual independently of PyPI releases.

## Evidence

The registry and HTTP implementation live in src/django_easymcp. The local example in examples/shop exercises both authentication modes. Examples must match these interfaces and the release status.
