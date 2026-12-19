FROM odoo:19.0

USER root
COPY requirements.txt /tmp/agent-requirements.txt

# The agent packages go to their own directory so they never overwrite the
# Debian packages that Odoo depends on.
#
# google-auth (deepagents -> langchain-google-genai -> google-genai) requires
# cryptography>=38.0.3, so pip also installs the newest cryptography from PyPI.
# PYTHONPATH comes first, so that copy would hide the system one, and the
# system pyOpenSSL 23.2 (imported by Odoo's ir_mail_server) breaks with
# cryptography>=42. We remove the PyPI copy and its build dependencies so the
# Ubuntu-maintained python3-cryptography (41.0.7, with security backports)
# satisfies google-auth instead. The last line fails the build if that changes.
RUN python3 -m pip install --no-cache-dir --target /opt/agent-packages -r /tmp/agent-requirements.txt \
    && rm -rf /opt/agent-packages/cryptography /opt/agent-packages/cryptography-* \
              /opt/agent-packages/cffi /opt/agent-packages/cffi-* /opt/agent-packages/_cffi_backend* \
              /opt/agent-packages/pycparser /opt/agent-packages/pycparser-* \
    && PYTHONPATH=/opt/agent-packages python3 -c "import cryptography, OpenSSL.SSL, google.auth, deepagents; assert cryptography.__file__.startswith('/usr/lib/python3/dist-packages/'), cryptography.__file__"

ENV PYTHONPATH=/opt/agent-packages
USER odoo
