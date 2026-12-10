# 정기 DB 백업 Cloud Run Job 이미지(L3, D-063). 백엔드 api 이미지와 분리.
# 운영 DB가 PostgreSQL 17이라 pg_dump·pg_restore도 17(공식 PGDG apt 저장소, postgresql.org/download/linux/debian 수동 설정 방법).
# 빌드(backend 폴더에서): gcloud builds submit backup --tag asia-northeast1-docker.pkg.dev/ai-travel-route-516913/web/backup:<태그> --project ai-travel-route-516913 --gcs-source-staging-dir gs://ai-travel-route-516913-build-us/source --gcs-log-dir gs://ai-travel-route-516913-build-us/logs
FROM python:3.11-slim

RUN set -eux; \
    apt-get update; \
    apt-get install -y --no-install-recommends curl ca-certificates gpg; \
    install -d /usr/share/postgresql-common/pgdg; \
    curl -o /usr/share/postgresql-common/pgdg/apt.postgresql.org.asc --fail https://www.postgresql.org/media/keys/ACCC4CF8.asc; \
    gpg --show-keys --with-colons /usr/share/postgresql-common/pgdg/apt.postgresql.org.asc \
      | grep -q '^fpr:::::::::B97B0AFCAA1A47F044F244A07FCC7D46ACCC4CF8:$'; \
    . /etc/os-release; \
    printf 'Types: deb\nURIs: https://apt.postgresql.org/pub/repos/apt\nSuites: %s-pgdg\nArchitectures: %s\nComponents: main\nSigned-By: /usr/share/postgresql-common/pgdg/apt.postgresql.org.asc\n' \
      "$VERSION_CODENAME" "$(dpkg --print-architecture)" > /etc/apt/sources.list.d/pgdg.sources; \
    apt-get update; \
    apt-get install -y --no-install-recommends postgresql-client-17; \
    apt-get purge -y --auto-remove curl gpg; \
    rm -rf /var/lib/apt/lists/*; \
    pg_dump --version | grep -q ' 17\.'

WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY backup.py .
ENV PYTHONUNBUFFERED=1
# 일반 사용자로 실행(덤프는 tempfile 임시 폴더에만 씀). Debian 기본 계정에 이미 backup이 있어 이름을 dbbackup으로
RUN useradd --system --uid 10001 dbbackup
USER dbbackup
CMD ["python", "backup.py"]
