FROM python:3.12-slim

# This host's apt mirror repeatedly hangs indefinitely fetching the ~9.6MB
# package index over the container's network (small files are fine); force
# a hard timeout and retries so it aborts and reconnects instead of hanging.
RUN printf 'Acquire::http::Timeout "20";\nAcquire::https::Timeout "20";\nAcquire::Retries "8";\nAcquire::http::Pipeline-Depth "0";\n' \
    > /etc/apt/apt.conf.d/99no-hang

# WeasyPrint system dependencies
RUN apt-get update && apt-get install -y --no-install-recommends \
    libpango-1.0-0 libpangocairo-1.0-0 libgdk-pixbuf-2.0-0 libffi-dev \
    libcairo2 shared-mime-info fonts-dejavu-core \
    && rm -rf /var/lib/apt/lists/*

# Amharic/Ethiopic script support for the maintenance form's issue/resolution
# text: DejaVu has no Ethiopic glyphs. Fetched directly from GitHub's CDN
# (fast/reliable here) rather than the much larger fonts-noto-core apt
# package, which hung repeatedly on this host's slow/flaky Debian mirror.
RUN python3 -c "\
import urllib.request, os; \
url = 'https://raw.githubusercontent.com/google/fonts/main/ofl/notosansethiopic/NotoSansEthiopic%5Bwdth,wght%5D.ttf'; \
os.makedirs('/usr/share/fonts/truetype/noto-ethiopic', exist_ok=True); \
urllib.request.urlretrieve(url, '/usr/share/fonts/truetype/noto-ethiopic/NotoSansEthiopic.ttf')" \
    && fc-cache -f

WORKDIR /srv

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY app ./app

EXPOSE 8000
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
