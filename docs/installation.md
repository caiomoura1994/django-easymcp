# Installation

Choose a package variant for your project's authentication and input types. The base package has one direct dependency, Django.

## Get the package

Activate the virtual environment for your Django project. Choose one command below to install [Django EasyMCP from PyPI](https://pypi.org/project/django-easymcp/). Version 0.1.0 is an alpha release.

| Project needs | Command |
| --- | --- |
| Standalone functions | `python -m pip install django-easymcp` |
| Existing DRF views | `python -m pip install "django-easymcp[drf]"` |
| OAuth with standalone functions | `python -m pip install "django-easymcp[oauth]"` |
| OAuth and DRF views | `python -m pip install "django-easymcp[drf,oauth]"` |
| Pydantic models and richer type hints | `python -m pip install "django-easymcp[pydantic]"` |

Combine extras in the brackets. If you have a wheel, install that file directly. For example, to enable both DRF and OAuth, run this beside the wheel.

```sh
python -m pip install "./django_easymcp-0.1.0-py3-none-any.whl[drf,oauth]"
```

## Supported versions

- Python 3.11 or later. Keep the Python version compatible with the Django release in the project.
- Django 5.2, 6.0 and 6.1 are the main test targets. The test suite also covers Django 4.2, 5.0 and 5.1 as experimental legacy versions. Check [Django's supported releases](https://www.djangoproject.com/download/) for production use.
- Optional integrations use DRF 3.16 or later in the 3.x series, Django OAuth Toolkit 3.4.2 or later in 3.x, and Pydantic 2.11 or later in 2.x.

## Choose authentication

| Mode | Use it for |
| --- | --- |
| [`auth=public`](quickstart.md) | Context-free functions anyone may run. |
| [`auth="drf"`](quickstart-drf.md) | Clients that already send your API's credentials. |
| [`auth="oauth"`](oauth.md) | Interactive Django login and revocable client access. |
| [Custom callable](functions.md#use-the-authenticated-account) | Standalone functions with a project-specific credential check. |

## Configure Django

For non-OAuth servers, add the library to the project's existing settings. For DRF, also include `"rest_framework"` if the project does not have it yet.

```python config/settings.py
INSTALLED_APPS += ["django_easymcp"]
```

For OAuth, use the [setup command](oauth.md#set-up-a-project-with-the-cli) to configure the provider, URLs and database migrations.

## Verify the installation

Run these commands beside your project's `manage.py` after registering a tool and mounting its endpoint.

```sh
python -m pip show django-easymcp
python manage.py check
```

Django's URL checks compile the registry and report invalid registrations. Follow the [quickstart](quickstart.md#call-the-tool) to make the first request.
