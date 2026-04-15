# --- Build stage ---
FROM node:20-alpine AS build

WORKDIR /usr/src/app

COPY package*.json ./
RUN npm ci

COPY . .

ARG VITE_API_BASE
ENV VITE_API_BASE=$VITE_API_BASE

RUN npm run build

# --- Production stage ---
FROM node:20-alpine

RUN npm install -g serve

WORKDIR /usr/src/app
COPY --from=build /usr/src/app/dist ./dist

EXPOSE ${PORT:-5173}

CMD sh -c "serve -s dist -l ${PORT:-5173}"
