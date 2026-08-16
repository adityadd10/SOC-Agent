#!/bin/sh
# Creates the topic map defined in docs/architecture/07-kafka-api-contract.md §1.
# Idempotent (--if-not-exists) so it's safe to run every time the stack starts.
set -eu

BOOTSTRAP="kafka:9092"
BIN="/opt/kafka/bin/kafka-topics.sh"

create_topic() {
  name="$1"
  partitions="$2"
  retention_ms="$3"
  echo "Creating topic: $name (partitions=$partitions, retention_ms=$retention_ms)"
  "$BIN" --bootstrap-server "$BOOTSTRAP" \
    --create --if-not-exists \
    --topic "$name" \
    --partitions "$partitions" \
    --replication-factor 1 \
    --config "retention.ms=$retention_ms"
}

SEVEN_DAYS_MS=604800000
THIRTY_DAYS_MS=2592000000

# 8 raw topics — one per source, per M7 (independent failure isolation per source)
create_topic "raw.aws_cloudtrail"  3 "$SEVEN_DAYS_MS"
create_topic "raw.azure_activity"  3 "$SEVEN_DAYS_MS"
create_topic "raw.gcp_audit"       3 "$SEVEN_DAYS_MS"
create_topic "raw.windows_event"   3 "$SEVEN_DAYS_MS"
create_topic "raw.linux_syslog"    3 "$SEVEN_DAYS_MS"
create_topic "raw.firewall"        3 "$SEVEN_DAYS_MS"
create_topic "raw.vpn"             3 "$SEVEN_DAYS_MS"
create_topic "raw.dns"             3 "$SEVEN_DAYS_MS"

# Normalized topic — uniform downstream consumption regardless of source
create_topic "normalized.events"   3 "$SEVEN_DAYS_MS"

# Dead-letter topic — malformed events are logged here, never silently dropped
create_topic "normalization.dlq"   1 "$THIRTY_DAYS_MS"

echo "All topics created. Current topic list:"
"$BIN" --bootstrap-server "$BOOTSTRAP" --list
