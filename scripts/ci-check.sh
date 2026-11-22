#!/bin/sh
# Run only inside the secret-free candidate container, never against production data.
set -eu
cd /work/web
npm ci
npm test
# Vite generates the ignored route tree required by TypeScript in a clean checkout.
npm run build
npx tsc -b --noEmit
cd /work/server
unformatted="$(gofmt -l .)"
if [ -n "$unformatted" ]; then
  printf 'Go files are not formatted:\n%s\n' "$unformatted" >&2
  exit 1
fi
go vet ./...
go test -race -short ./...
CGO_ENABLED=0 go test -short ./...
