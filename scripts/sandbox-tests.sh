#!/usr/bin/env bash
# Run only the live sandbox tests. Keys come from the macOS Keychain via secret-run
# (labels: plaid-sandbox-client-id, plaid-sandbox-secret, stripe-test-secret-key).
# Never paste keys into a chat or a file.
set -euo pipefail
secret-run --allow-host sandbox.plaid.com,api.stripe.com \
  --env PLAID_CLIENT_ID='{{secret:plaid-sandbox-client-id}}' \
  --env PLAID_SECRET='{{secret:plaid-sandbox-secret}}' \
  --env STRIPE_SECRET_KEY='{{secret:stripe-test-secret-key}}' \
  -- uv run pytest -q -ra -m sandbox
