# Lab Paper Management System: pgAdmin 4 Setup Guide

This guide covers how to install **pgAdmin 4** (the graphical interface for our PostgreSQL database) and connect it to the local Dockerized Bilsen database.

---

## Part 1: Installation

### Windows

1. Navigate to the official pgAdmin download page: [pgadmin.org/download/pgadmin-4-windows/](https://www.pgadmin.org/download/pgadmin-4-windows/)
2. Click on the latest version (e.g., pgAdmin 4 vX.X).
3. Download the `.exe` installer.
4. Run the installer and follow the standard setup wizard.
5. Search for **"pgAdmin 4"** in your Start menu to launch the application.

### macOS

1. Navigate to the official pgAdmin download page: [pgadmin.org/download/pgadmin-4-macos/](https://www.pgadmin.org/download/pgadmin-4-macos/)
2. Click on the latest version and download the `.dmg` file.
3. Double-click the `.dmg` file to mount it.
4. Drag and drop the **pgAdmin 4** app icon into your `Applications` folder.
5. Launch pgAdmin 4 from your Applications folder or Spotlight search.

> [!NOTE]
> On the first launch, macOS might ask you to confirm opening an app downloaded from the internet.

### Linux (Ubuntu/Debian)

Open your terminal and run the following commands to install the pgAdmin 4 desktop application:

```bash
# Setup the public key for the repository
curl -fsS https://www.pgadmin.org/static/packages_pgadmin_org.pub | sudo gpg --dearmor -o /usr/share/keyrings/packages-pgadmin-org.gpg

# Create the repository configuration file
sudo sh -c 'echo "deb [signed-by=/usr/share/keyrings/packages-pgadmin-org.gpg] https://ftp.postgresql.org/pub/pgadmin/pgadmin4/apt/$(lsb_release -cs) pgadmin4 main" > /etc/apt/sources.list.d/pgadmin4.list && apt update'

# Install for desktop mode
sudo apt install pgadmin4-desktop
```

Launch by searching for **"pgAdmin 4"** in your application launcher.

---

## Part 2: Connecting to the Local Database

**Prerequisite:** Ensure that your local Docker containers are running by executing `docker compose up -d` in the root of the project directory (`Team4/`).

1. Open **pgAdmin 4**.
2. If prompted, set a **master password** for pgAdmin itself. This secures your saved database credentials.
3. In the left-hand **Browser** pane, right-click on **Servers** → **Register** → **Server...**
4. Configure the server using the exact details below:

### General Tab

| Setting | Value |
|---------|-------|
| **Name** | `lab-paper-management-system` |

### Connection Tab

| Setting | Value | Notes |
|---------|-------|-------|
| **Host name/address** | `localhost` | `127.0.0.1` also works. |
| **Port** | `5432` | Standard Postgres port mapped via Docker. |
| **Maintenance database** | `lab_papers` | Matches our Docker configuration. |
| **Username** | `postgres` | Default superuser. |
| **Password** | `postgres` | Check **"Save password"** to avoid re-typing. |

5. Click **Save**.

You should now see **lab-paper-management-system** in your left-hand menu. To view the tables, expand the tree:

```
lab-paper-management-system → Databases → lab_papers → Schemas → public → Tables
```

> [!NOTE]
> If the **Tables** folder is empty, you need to run the Alembic database migrations:
> ```bash
> docker compose run --rm fastapi-app uv run alembic upgrade head
> ```
> Then right-click the **Tables** folder in pgAdmin and select **Refresh**.
