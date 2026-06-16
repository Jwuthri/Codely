.PHONY: setup test build dev backend lint clean

setup:               ## Build the Rust core + backend venv, install frontend deps
	uv sync --group dev --directory backend
	cd frontend && npm install

test:                ## Run the backend test suite
	uv run --group dev --directory backend pytest -q

build:               ## Build the renderer + type-check
	cd frontend && npx tsc --noEmit && npm run build:renderer

dev:                 ## Launch backend + Vite + Electron together
	cd frontend && npm run dev

backend:             ## Run only the backend (REST + WebSocket)
	uv run --directory backend codely-backend

clean:
	rm -rf core/target backend/.venv frontend/node_modules frontend/dist
