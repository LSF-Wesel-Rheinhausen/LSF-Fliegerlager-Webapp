# Gunicorn 27 parser compatibility

- Keep Gunicorn's native chunk parser and its validation behavior while enforcing
  the repository's 8 KiB chunk metadata line bound.
- Update the startup guard to support Gunicorn 27.0.1.
