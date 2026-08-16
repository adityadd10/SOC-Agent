# SOC Intelligence Platform — frontend image.
#
# Runs the Vite dev server, not a production build (docs/architecture/01-system-architecture.md
# §5: "Frontend — separate container (dev server in v1, would be a static build
# behind nginx in production)"). Vite env vars (VITE_*) are read at dev-server
# startup, so values passed via docker-compose `environment:` are picked up
# fresh each container start — unlike a baked production build, where they'd be
# frozen in at build time.

FROM node:22-slim

WORKDIR /app

COPY package.json package-lock.json ./
RUN npm ci

COPY . .

EXPOSE 5173

CMD ["npm", "run", "dev", "--", "--host"]
