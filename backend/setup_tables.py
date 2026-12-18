"""
Create the 4 DynamoDB tables for Blanket Run in ap-south-1.

Safe to re-run: skips tables that already exist and waits until all tables are ACTIVE.
Only key attributes are declared in AttributeDefinitions because DynamoDB is schemaless
for non-key attributes.
"""

from __future__ import annotations

from botocore.exceptions import ClientError

from claims import (
    BUNDLES_TABLE,
    CLAIMS_TABLE,
    DONATIONS_TABLE,
    REGION,
    REQUESTS_TABLE,
    SHELTERS_TABLE,
    get_dynamodb_client,
)

# Table definitions: only primary key (and GSI key) attributes appear in AttributeDefinitions.
TABLE_SPECS = [
    {
        "TableName": BUNDLES_TABLE,
        "BillingMode": "PAY_PER_REQUEST",
        "KeySchema": [{"AttributeName": "bundleId", "KeyType": "HASH"}],
        "AttributeDefinitions": [{"AttributeName": "bundleId", "AttributeType": "S"}],
    },
    {
        "TableName": SHELTERS_TABLE,
        "BillingMode": "PAY_PER_REQUEST",
        "KeySchema": [{"AttributeName": "shelterId", "KeyType": "HASH"}],
        "AttributeDefinitions": [{"AttributeName": "shelterId", "AttributeType": "S"}],
    },
    {
        "TableName": REQUESTS_TABLE,
        "BillingMode": "PAY_PER_REQUEST",
        "KeySchema": [{"AttributeName": "requestId", "KeyType": "HASH"}],
        "AttributeDefinitions": [{"AttributeName": "requestId", "AttributeType": "S"}],
    },
    {
        "TableName": CLAIMS_TABLE,
        "BillingMode": "PAY_PER_REQUEST",
        "KeySchema": [{"AttributeName": "claimId", "KeyType": "HASH"}],
        "AttributeDefinitions": [
            {"AttributeName": "claimId", "AttributeType": "S"},
            # bundleId must be declared here because it is the partition key of the byBundle GSI.
            {"AttributeName": "bundleId", "AttributeType": "S"},
        ],
        "GlobalSecondaryIndexes": [
            {
                "IndexName": "byBundle",
                "KeySchema": [{"AttributeName": "bundleId", "KeyType": "HASH"}],
                "Projection": {"ProjectionType": "ALL"},
            }
        ],
    },
    {
        "TableName": DONATIONS_TABLE,
        "BillingMode": "PAY_PER_REQUEST",
        "KeySchema": [{"AttributeName": "donationId", "KeyType": "HASH"}],
        "AttributeDefinitions": [{"AttributeName": "donationId", "AttributeType": "S"}],
    },
]


def setup_tables() -> None:
    """Create missing Blanket Run tables and wait until all are ACTIVE."""
    client = get_dynamodb_client()
    waiter = client.get_waiter("table_exists")

    for spec in TABLE_SPECS:
        name = spec["TableName"]
        try:
            desc = client.describe_table(TableName=name)
            status = desc["Table"]["TableStatus"]
            print(f"[SKIP] Table '{name}' already exists in {REGION} (status={status}).")
        except ClientError as exc:
            if exc.response.get("Error", {}).get("Code") != "ResourceNotFoundException":
                raise
            print(f"[CREATE] Creating table '{name}' (BillingMode=PAY_PER_REQUEST)...")
            client.create_table(**spec)

        # Wait until DynamoDB finishes provisioning and marks the table ACTIVE.
        waiter.wait(TableName=name)
        final_status = client.describe_table(TableName=name)["Table"]["TableStatus"]
        print(f"[ACTIVE] Table '{name}' is {final_status}.")


if __name__ == "__main__":
    setup_tables()
