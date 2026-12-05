# Deploying Maintenix on AWS

This guide takes Maintenix from local development to a Docker container on EC2,
with photos in S3, an audit trail in DynamoDB and a Lambda function that logs
every upload. All commands use the AWS CLI. Region: `ap-south-1` (Mumbai).

## Architecture

```mermaid
flowchart LR
    U[Browser] --> E[EC2 instance<br/>Docker: Django + gunicorn]
    E -->|photos, pre-signed URLs| S3[(S3 private bucket)]
    E -->|request events| D[(DynamoDB maintenix-audit)]
    S3 -->|ObjectCreated event| L[Lambda upload-logger]
    L -->|photo_uploaded item| D
    E --> M[(MySQL container)]
    IAM[IAM role on EC2] -.permissions.-> E
```

## 0. Before you start

1. Install the [AWS CLI](https://docs.aws.amazon.com/cli/latest/userguide/getting-started-install.html) and run `aws configure` with an IAM user (not the root account).
2. **Create a billing alarm** (Billing console, Budgets, a zero-spend or small budget) so a mistake cannot cost you money.
3. Set variables used below:

```bash
export REGION=ap-south-1
export ACCOUNT_ID=$(aws sts get-caller-identity --query Account --output text)
export BUCKET=maintenix-photos-$ACCOUNT_ID     # bucket names are global, so make it unique
```

## 1. S3 bucket for photos (private)

```bash
aws s3api create-bucket --bucket $BUCKET --region $REGION \
  --create-bucket-configuration LocationConstraint=$REGION
aws s3api put-public-access-block --bucket $BUCKET \
  --public-access-block-configuration BlockPublicAcls=true,IgnorePublicAcls=true,BlockPublicPolicy=true,RestrictPublicBuckets=true
```

The bucket stays private. Django hands out pre-signed URLs that expire after 1 hour.

## 2. DynamoDB audit table

```bash
aws dynamodb create-table --region $REGION --table-name maintenix-audit \
  --attribute-definitions AttributeName=entity,AttributeType=S AttributeName=event_ts,AttributeType=S \
  --key-schema AttributeName=entity,KeyType=HASH AttributeName=event_ts,KeyType=RANGE \
  --billing-mode PAY_PER_REQUEST
```

`entity` is `REQUEST#<id>` (written by Django) or `PHOTO#<s3 key>` (written by Lambda).

## 3. IAM role for the EC2 instance (least privilege)

```bash
sed -e "s/BUCKET_NAME/$BUCKET/g" -e "s/REGION/$REGION/g" -e "s/ACCOUNT_ID/$ACCOUNT_ID/g" \
  aws/iam/app-policy.json > /tmp/app-policy.json

aws iam create-policy --policy-name MaintenixAppPolicy --policy-document file:///tmp/app-policy.json
aws iam create-role --role-name MaintenixEc2Role --assume-role-policy-document file://aws/iam/ec2-trust-policy.json
aws iam attach-role-policy --role-name MaintenixEc2Role \
  --policy-arn arn:aws:iam::$ACCOUNT_ID:policy/MaintenixAppPolicy
aws iam create-instance-profile --instance-profile-name MaintenixEc2Profile
aws iam add-role-to-instance-profile --instance-profile-name MaintenixEc2Profile --role-name MaintenixEc2Role
```

The app can only read/write objects in this one bucket and write/query one table. No access keys are stored anywhere.

## 4. Lambda function: log photo uploads

```bash
sed -e "s/REGION/$REGION/g" -e "s/ACCOUNT_ID/$ACCOUNT_ID/g" \
  aws/iam/lambda-policy.json > /tmp/lambda-policy.json

aws iam create-role --role-name MaintenixLambdaRole --assume-role-policy-document file://aws/iam/lambda-trust-policy.json
aws iam attach-role-policy --role-name MaintenixLambdaRole \
  --policy-arn arn:aws:iam::aws:policy/service-role/AWSLambdaBasicExecutionRole
aws iam put-role-policy --role-name MaintenixLambdaRole --policy-name WriteAuditItems \
  --policy-document file:///tmp/lambda-policy.json
sleep 10   # let the new role propagate

(cd aws/lambda/upload_logger && zip -q /tmp/upload_logger.zip lambda_function.py)
aws lambda create-function --region $REGION --function-name maintenix-upload-logger \
  --runtime python3.12 --handler lambda_function.lambda_handler \
  --role arn:aws:iam::$ACCOUNT_ID:role/MaintenixLambdaRole \
  --zip-file fileb:///tmp/upload_logger.zip \
  --environment "Variables={TABLE_NAME=maintenix-audit}"
```

Allow S3 to call the function, then connect the bucket event:

```bash
aws lambda add-permission --region $REGION --function-name maintenix-upload-logger \
  --statement-id s3-invoke --action lambda:InvokeFunction --principal s3.amazonaws.com \
  --source-arn arn:aws:s3:::$BUCKET --source-account $ACCOUNT_ID

sed -e "s/REGION/$REGION/g" -e "s/ACCOUNT_ID/$ACCOUNT_ID/g" \
  aws/s3-notification.json > /tmp/s3-notification.json
aws s3api put-bucket-notification-configuration --bucket $BUCKET \
  --notification-configuration file:///tmp/s3-notification.json
```

## 5. Launch the EC2 instance

In the EC2 console: launch a **t3.micro (or t2.micro) Amazon Linux 2023** instance (Free Tier eligible
in most accounts), choose **MaintenixEc2Profile** under *Advanced details, IAM instance profile*, and
use a security group that allows **SSH (22) from your IP only** and **HTTP (80)** from anywhere.

SSH in, then:

```bash
sudo dnf install -y docker git
sudo systemctl enable --now docker
sudo usermod -aG docker ec2-user          # log out and back in afterwards
sudo mkdir -p /usr/local/lib/docker/cli-plugins
sudo curl -SL https://github.com/docker/compose/releases/latest/download/docker-compose-linux-x86_64 \
  -o /usr/local/lib/docker/cli-plugins/docker-compose
sudo chmod +x /usr/local/lib/docker/cli-plugins/docker-compose
```

## 6. Run the app

```bash
git clone https://github.com/meghana-kolipaka/maintenix_complete_project.git
cd maintenix_complete_project
cp .env.example .env
nano .env
```

Set at least (replace the values in angle brackets):

```
DJANGO_SECRET_KEY=<long random string>
DJANGO_DEBUG=0
DJANGO_ALLOWED_HOSTS=<EC2 public IP or DNS name>
DJANGO_CSRF_TRUSTED_ORIGINS=http://<EC2 public IP or DNS name>
WEB_PORT=80
DB_PASSWORD=<strong password>
USE_S3=1
AWS_STORAGE_BUCKET_NAME=<your bucket name>
AUDIT_BACKEND=dynamodb
```

Then:

```bash
docker compose up -d --build
docker compose exec web python manage.py seed_demo
docker compose exec web python manage.py createsuperuser
```

Open `http://<EC2 public IP>/`.

## 7. Verify each piece

| Check | How |
|---|---|
| Photos go to S3 | Report an issue with a photo, then `aws s3 ls s3://$BUCKET/problem_photos/` |
| Pre-signed URLs | The image URL on the request page contains `X-Amz-Signature` |
| Audit trail | `aws dynamodb scan --table-name maintenix-audit --region $REGION` shows `created`, `assigned`, `status_changed` items |
| Lambda | The same scan shows `PHOTO#...` items with `photo_uploaded`; logs are in CloudWatch under `/aws/lambda/maintenix-upload-logger` |

## 8. Clean up (avoid charges)

```bash
aws s3 rm s3://$BUCKET --recursive && aws s3api delete-bucket --bucket $BUCKET
aws dynamodb delete-table --table-name maintenix-audit --region $REGION
aws lambda delete-function --function-name maintenix-upload-logger --region $REGION
```

Then terminate the EC2 instance and delete the IAM roles, policy and instance profile.

## Notes and limits

- The site is served over plain HTTP on port 80. Add HTTPS (a load balancer with ACM, or a reverse proxy with Let's Encrypt) before using it for anything real.
- MySQL runs in a container on the same instance for simplicity. A managed database (RDS) would be the production choice.
- ECS and Kubernetes are not used in this project.
