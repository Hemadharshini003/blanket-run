# Blanket Run — Phase 1 (DynamoDB Layer)

Minimal, transactional DynamoDB inventory & claims backend in Python (`boto3`) for region `ap-south-1`.

## Setup & Run Commands

Run all commands from inside the `backend/` directory.

1. **Create and activate a virtual environment**

   ```bash
   python -m venv .venv
   ```

   - **Windows (PowerShell):**
     ```powershell
     .\.venv\Scripts\Activate.ps1
     ```
   - **Mac / Linux:**
     ```bash
     source .venv/bin/activate
     ```

2. **Install dependencies (`boto3` only)**

   ```bash
   pip install -r requirements.txt
   ```

3. **Configure AWS credentials (region `ap-south-1`)**

   ```bash
   aws configure
   ```
   Enter your AWS Access Key ID, Secret Access Key, default region `ap-south-1`, and output format `json`.
   *(Optional local fallback without an AWS account: set `DYNAMODB_ENDPOINT=http://localhost:8000` when running DynamoDB Local.)*

4. **Create tables, seed data, and run tests**

   ```bash
   python setup_tables.py
   python reset_demo.py   # Run before every demo run to reset all 4 tables cleanly
   python test_double_claim.py
   python lambda/build_zip.py
   python lambda/test_handler.py
   python lambda/test_urgency.py
   python lambda/test_trip.py
   ```

## DynamoDB Concepts Used

- **Schemaless Attributes & `PAY_PER_REQUEST`**: Only primary keys (`bundleId`, `shelterId`, `requestId`, `claimId`) and GSI keys (`bundleId` on `byBundle`) are defined upfront; on-demand billing scales automatically with zero capacity planning.
- **`TransactWriteItems`**: Executes multiple writes across `Bundles`, `Requests`, and `Claims` as an all-or-nothing atomic unit so stock and transit counts never drift.
- **`ConditionExpression`**: Enforces business invariants inside the database (e.g., `available >= :q`, `status = :claimed`) before any write commits.
- **`CancellationReasons`**: Returned inside `TransactionCanceledException` to pinpoint which exact table/condition failed (`Only 10 left` vs `Request only needs Y more`).
- **GSI (`byBundle`)**: Projects all `Claims` attributes indexed by `bundleId` so future phases can query all claims for a collection point without scanning the table.

## IAM Policies

### (a) Lambda Execution Role (`blanketrun-lambda-role`)

**1. Trust Policy** (lets AWS Lambda assume this role):

```json
{
  "Version": "2012-10-17",
  "Statement": [
    {
      "Effect": "Allow",
      "Principal": { "Service": "lambda.amazonaws.com" },
      "Action": "sts:AssumeRole"
    }
  ]
}
```

**2. Permissions Policy** (DynamoDB tables + `byBundle` index + CloudWatch Logs basic execution):

Attach AWS managed policy `AWSLambdaBasicExecutionRole` (for CloudWatch Logs: `logs:CreateLogGroup`, `logs:CreateLogStream`, `logs:PutLogEvents`), plus this inline DynamoDB policy (replace `<ACCOUNT_ID>` with your 12-digit AWS account ID):

```json
{
  "Version": "2012-10-17",
  "Statement": [
    {
      "Effect": "Allow",
      "Action": [
        "dynamodb:CreateTable",
        "dynamodb:DescribeTable",
        "dynamodb:PutItem",
        "dynamodb:GetItem",
        "dynamodb:UpdateItem",
        "dynamodb:Query",
        "dynamodb:Scan",
        "dynamodb:TransactWriteItems"
      ],
      "Resource": [
        "arn:aws:dynamodb:ap-south-1:<ACCOUNT_ID>:table/Bundles",
        "arn:aws:dynamodb:ap-south-1:<ACCOUNT_ID>:table/Shelters",
        "arn:aws:dynamodb:ap-south-1:<ACCOUNT_ID>:table/Requests",
        "arn:aws:dynamodb:ap-south-1:<ACCOUNT_ID>:table/Claims",
        "arn:aws:dynamodb:ap-south-1:<ACCOUNT_ID>:table/Claims/index/byBundle",
        "arn:aws:dynamodb:ap-south-1:<ACCOUNT_ID>:table/Donations"
      ]
    }
  ]
}
```

### (b) Local Developer IAM User

Your personal IAM user (`aws configure`) only needs the same DynamoDB permissions above (plus `dynamodb:DeleteItem` on all tables if you re-run `reset_demo.py`) for **local runs** (`setup_tables.py`, `seed_data.py`, `reset_demo.py`, `test_double_claim.py`, `lambda/test_*.py`). Once deployed, the Lambda function uses `blanketrun-lambda-role`, not your user keys.

## Manual AWS Console Steps (Phase 2 Deploy — Region `ap-south-1`)

1. **Create the Lambda Execution Role**:
   - Open **AWS Console → IAM → Roles → Create role**.
   - Select **AWS service** → Use case **Lambda** → **Next**.
   - Search and check **`AWSLambdaBasicExecutionRole`** → **Next**.
   - Role name: `blanketrun-lambda-role` → **Create role**.
   - Open `blanketrun-lambda-role` → **Add permissions → Create inline policy → JSON**, paste the DynamoDB Permissions Policy above (with your `<ACCOUNT_ID>`), and save it as `blanketrun-dynamodb-policy`.
2. **Create the Lambda Function**:
   - Make sure you are in region **Asia Pacific (Mumbai) `ap-south-1`** (top-right bar).
   - Open **Lambda → Create function → Author from scratch**.
   - Function name: `blanketrun-api`.
   - Runtime: **Python 3.12**.
   - Under **Permissions → Change default execution role**, choose **Use an existing role** → `blanketrun-lambda-role` → **Create function**.
   - Go to **Configuration → General configuration → Edit**: set **Timeout** to `15 sec` and **Memory** to `256 MB` → **Save**.
3. **Upload `lambda.zip`**:
   - Locally run `python lambda/build_zip.py` inside `backend/` to generate `backend/lambda/lambda.zip`.
   - In Lambda **Code** tab → **Upload from → .zip file** → select `backend/lambda/lambda.zip` → **Save**.
   - Verify **Runtime settings → Handler** is `handler.lambda_handler`.
4. **Create HTTP API with `$default` Route + Lambda Integration**:
   - Open **API Gateway → Create API → HTTP API → Build**.
   - Click **Add integration** → **Lambda** → pick `blanketrun-api` (leave Version `2.0`).
   - API name: `blanketrun-http-api` → **Next**.
   - On **Configure routes**, set Method `ANY` (or `$default`), Resource path `$default`, Integration target `blanketrun-api` → **Next**.
   - Leave stage as `$default` (auto-deploy enabled) → **Next** → **Create**.
5. **Enable CORS**:
   - In your HTTP API left menu, open **Develop → CORS → Configure**.
   - Set **Access-Control-Allow-Origin**: `*`
   - Set **Access-Control-Allow-Headers**: `Content-Type`
   - Set **Access-Control-Allow-Methods**: `GET`, `POST`, `PATCH`, `OPTIONS`
   - Click **Save**.
6. **Copy the Invoke URL**:
   - Go to **Deploy → Stages → $default** (or API overview) and copy the **Invoke URL** (looks like `https://abc123xyz.execute-api.ap-south-1.amazonaws.com`).
7. **Create EventBridge Rule (`rate(10 minutes)`)**:
   - Open **Amazon EventBridge → Rules → Create rule**.
   - Name: `blanketrun-expire-claims`, Event bus: `default`, Rule type: **Schedule** → **Continue in EventBridge Scheduler** (or **Continue to create rule**).
   - Set schedule pattern to **Rate-based schedule**: `10` **Minutes** (`rate(10 minutes)`).
   - Target: **AWS service → Lambda function** → `blanketrun-api` → **Create**.
8. **Verify / Add Lambda Permission for EventBridge**:
   - If you created a standard EventBridge Rule in the console, AWS adds the resource-based policy automatically. To verify (or add manually if using CLI/Scheduler):
   - Open **Lambda → `blanketrun-api` → Configuration → Permissions → Resource-based policy statements**.
   - Confirm a statement exists allowing `events.amazonaws.com` (action `lambda:InvokeFunction`) from your rule ARN. If missing, add it with:
     ```bash
     aws lambda add-permission --function-name blanketrun-api --statement-id allow-eventbridge-expire --action lambda:InvokeFunction --principal events.amazonaws.com --source-arn arn:aws:events:ap-south-1:<ACCOUNT_ID>:rule/blanketrun-expire-claims
     ```
9. **View CloudWatch Logs**:
   - Open **Lambda → `blanketrun-api` → Monitor → View CloudWatch logs** (or **CloudWatch → Log groups → `/aws/lambda/blanketrun-api`**) and click the latest log stream.
10. **Test `GET /bundles` with `curl`**:
    ```bash
    curl https://<YOUR_API_ID>.execute-api.ap-south-1.amazonaws.com/bundles
    ```

### Redeploying After Code Changes (e.g. Phase 4 Urgency Score)

1. Inside `backend/`, rebuild the zip (includes `handler.py`, `claims.py`, and `urgency.py`):
   ```bash
   python lambda/build_zip.py
   ```
2. Open **AWS Console → Lambda → `blanketrun-api` → Code → Upload from → .zip file** and upload the updated `backend/lambda/lambda.zip`.
3. **Important (No VPC)**: Leave **Configuration → VPC** set to **None**. Keeping the Lambda outside a VPC gives it default outbound internet access so `urgency.py` can reach `api.open-meteo.com` without needing a NAT Gateway.
4. *(Optional)* To simulate a cold night on the backend without passing `?demoTemp=...`, set Lambda environment variable `DEMO_TEMP_C=4` under **Configuration → Environment variables**.
