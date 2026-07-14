"""Seed a default client and project for local development.

Run with:  uv run python -m app.db.seed
"""
from __future__ import annotations

from sqlalchemy import select

from app.db.session import SessionLocal
from app.models import Client, Project

DEFAULT_CLIENT_NAME = "Mondelez International"
DEFAULT_CLIENT_CODE = "MDLZ"
DEFAULT_PROJECT_NAME = "AMS Analytics"
DEFAULT_PROJECT_CODE = "AMS"


def seed_default_data() -> None:
    db = SessionLocal()
    try:
        client = db.scalar(select(Client).where(Client.code == DEFAULT_CLIENT_CODE))
        if client is None:
            client = Client(
                name=DEFAULT_CLIENT_NAME,
                code=DEFAULT_CLIENT_CODE,
                description="Default local development client.",
            )
            db.add(client)
            db.flush()
            print(f"Created client {client.name} ({client.code}).")
        else:
            print(f"Client already exists: {client.name} ({client.code}).")

        project = db.scalar(
            select(Project).where(
                Project.client_id == client.id,
                Project.code == DEFAULT_PROJECT_CODE,
            )
        )
        if project is None:
            project = Project(
                client_id=client.id,
                name=DEFAULT_PROJECT_NAME,
                code=DEFAULT_PROJECT_CODE,
                description="Default local development project.",
            )
            db.add(project)
            db.flush()
            print(f"Created project {project.name} ({project.code}).")
        else:
            print(f"Project already exists: {project.name} ({project.code}).")

        db.commit()
        print("---")
        print(f"Client ID:  {client.id}")
        print(f"Project ID: {project.id}")
        print("Use the Project ID above in the Upload Center.")
    finally:
        db.close()


if __name__ == "__main__":
    seed_default_data()
