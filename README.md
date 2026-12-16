![CI](https://github.com/meghana-kolipaka/maintenix_complete_project/actions/workflows/ci.yml/badge.svg)

# Maintenix

A role-based maintenance request management system built with **Django**. Reporters raise issues, managers assign technicians, and technicians update progress until the request is resolved.

## Features
- **Four user roles:** Reporter, Technician, Manager and Admin, with role-based access control
- **Report issues** with asset, location, priority and description
- **Photo attachments:** reporters attach a photo of the problem and technicians a photo of the repair (JPG/PNG/WebP, max 5 MB, validated)
- **Assign technicians** (managers and admins only)
- **Update status** (Assigned, In progress, Resolved); a resolution note is required to resolve a request
- **Dashboard** with live counts for total, pending, active and resolved requests
- **Search and filter** requests by keyword and status
- **Asset register** and user/role management through the Django admin panel
- **Automated tests:** 20 Django tests (role permissions, status rules, photo validation, audit trail) plus Lambda unit tests, run on every push with GitHub Actions
- **Cloud-ready:** Docker, photos in a private S3 bucket, a DynamoDB audit trail and a Lambda upload logger (see below)
- SQLite by default, optional MySQL support

## Screenshots
### Dashboard
![Dashboard](screenshots/dashboard.png)

### Requests list
![Requests list](screenshots/requests-list.png)

### Photo attachments
![Photo attachments](screenshots/photo-attachments.png)

## Tech stack
Python, Django, SQLite / MySQL, HTML, CSS, Docker, GitHub Actions, AWS (EC2, S3, IAM, Lambda, DynamoDB)

## Cloud architecture
```mermaid
flowchart LR
    U[Browser] --> E[EC2: Docker, Django + gunicorn]
    E -->|photos, pre-signed URLs| S3[(S3 private bucket)]
    E -->|request events| D[(DynamoDB audit table)]
    S3 -->|ObjectCreated event| L[Lambda upload logger]
    L --> D
    E --> M[(MySQL)]
```
- **Docker:** `Dockerfile` and `docker-compose.yml` (Django + gunicorn + MySQL); CI builds the image on every push.
- **S3 + IAM:** with `USE_S3=1`, photos are stored in a private bucket and served by 1-hour pre-signed URLs. On EC2 the app uses a least-privilege IAM role, so no access keys are stored.
- **DynamoDB:** with `AUDIT_BACKEND=dynamodb`, every request creation, assignment and status change is written to an audit table. A failure in AWS never breaks a user request.
- **Lambda:** an S3 upload event triggers `aws/lambda/upload_logger`, which logs each photo (size, type check) to the same table.
- Full step-by-step setup: [docs/aws-setup.md](docs/aws-setup.md)

### Run with Docker
```bash
cp .env.example .env      # set DB_PASSWORD and DJANGO_SECRET_KEY
docker compose up --build
docker compose exec web python manage.py seed_demo
```
Open http://localhost:8000/

## How to run
```bash
git clone https://github.com/meghana-kolipaka/maintenix_complete_project.git
cd maintenix_complete_project
python -m venv venv
venv\Scripts\activate          # Windows
pip install -r requirements.txt
python manage.py migrate
python manage.py seed_demo     # demo users and sample requests
python manage.py createsuperuser
python manage.py runserver
```
Open http://127.0.0.1:8000/

### Demo logins (created by `seed_demo`)
| Username | Role | Password |
|---|---|---|
| reporter1 | Reporter | demo12345 |
| tech1 | Technician | demo12345 |
| manager1 | Manager | demo12345 |

Superusers created with `createsuperuser` automatically get the Admin role.

## Run the tests
```bash
python manage.py test
cd aws/lambda/upload_logger && python -m unittest
```
AWS is mocked in the tests, so no AWS account is needed to run them.

## Workflow
1. A reporter submits a request, optionally with a photo of the problem.
2. A manager or admin assigns it to a technician.
3. The technician sets it to In progress, then Resolved with a resolution note and an optional repair photo.

## Author
Kolipaka Meghana: [LinkedIn](https://www.linkedin.com/in/meghana-kolipaka-1274c/) · [GitHub](https://github.com/meghana-kolipaka)

## Linux health check

`scripts/health_check.sh` checks whether the app responds and records disk usage and free memory in `~/health.log`. Tested on Ubuntu (WSL).

To run it every 5 minutes, add this line with `crontab -e`:

    */5 * * * * /bin/bash $HOME/maintenix_complete_project/scripts/health_check.sh
