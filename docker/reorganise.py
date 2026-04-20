"""
Runs during docker build to place source files into the correct
package structure regardless of whether the project is flat or nested.
"""
import os
import shutil
 
SRC = "/app/src"
APP = "/app"
 
PACKAGES = {
    "agents":  ["models.py", "postgres_agent.py", "clickhouse_agent.py", "orchestrator.py"],
    "catalog": ["openmetadata_client.py", "bootstrap.py"],
    "config":  ["settings.py"],
}
ROOT_FILES = ["gateway.py", "requirements.txt"]
 
 
def find_file(name):
    for root, _dirs, files in os.walk(SRC):
        if name in files:
            return os.path.join(root, name)
    return None
 
 
# Root files
for fname in ROOT_FILES:
    path = find_file(fname)
    if path:
        shutil.copy2(path, f"{APP}/{fname}")
        print(f"  copied {fname} -> /app/{fname}")
    else:
        print(f"  WARNING: {fname} not found in build context!")
 
# Package files
for pkg, files in PACKAGES.items():
    pkg_dir = f"{APP}/{pkg}"
    os.makedirs(pkg_dir, exist_ok=True)
    open(f"{pkg_dir}/__init__.py", "w").close()
    for fname in files:
        path = find_file(fname)
        if path:
            shutil.copy2(path, f"{pkg_dir}/{fname}")
            print(f"  copied {fname} -> /app/{pkg}/{fname}")
        else:
            print(f"  WARNING: {fname} not found!")
 
print("reorganise.py done.")
