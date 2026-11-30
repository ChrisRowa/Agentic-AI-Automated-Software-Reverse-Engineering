import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import asyncio
import io
import zipfile
import json
import httpx
from backend.main import app

async def run_trace():
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url='http://test', timeout=60.0) as client:
        # 1. Create project
        resp = await client.post('/api/v1/projects', json={'name': 'Phase 3 Sample Project'})
        pid = resp.json()['id']
        print('Created Project ID:', pid)

        # 2. Build ZIP with main.py, student.py, utils.py
        main_py = (
            "import os\n"
            "import json\n"
            "from student import Student\n"
            "from utils import calculate_marks\n\n"
            "def main():\n"
            '    s = Student("John")\n'
            "    calculate_marks()\n"
        ).encode('utf-8')

        student_py = (
            "class Student:\n"
            "    def __init__(self, name):\n"
            "        self.name = name\n\n"
            "    def display(self):\n"
            "        print(self.name)\n"
        ).encode('utf-8')

        utils_py = (
            "def calculate_marks():\n"
            "    return 100\n"
        ).encode('utf-8')

        buf = io.BytesIO()
        with zipfile.ZipFile(buf, 'w') as zf:
            zf.writestr('main.py', main_py)
            zf.writestr('student.py', student_py)
            zf.writestr('utils.py', utils_py)
        buf.seek(0)

        # 3. Upload ZIP
        req = client.build_request('POST', f'/api/v1/projects/{pid}/upload', files={'file': ('sample.zip', buf.getvalue(), 'application/zip')})
        req.read()
        up_resp = await client.send(req)
        print('Upload status:', up_resp.status_code)

        # 4. Wait for analysis terminal state
        while True:
            p = (await client.get(f'/api/v1/projects/{pid}')).json()
            if p['status'] in ('COMPLETED', 'FAILED', 'PARTIAL'):
                print('Analysis terminal status:', p['status'])
                print('Total files:', p['total_files'])
                print('Total classes:', p['total_classes'])
                print('Total functions:', p['total_functions'])
                break
            await asyncio.sleep(0.5)

        # 5. Query /imports endpoint!
        imp_resp = await client.get(f'/api/v1/projects/{pid}/imports')
        print('Imports response status code:', imp_resp.status_code)
        imp_data = imp_resp.json()
        print('Imports response JSON:')
        print(json.dumps(imp_data, indent=2))

        # 6. Query /overview endpoint!
        ov_resp = await client.get(f'/api/v1/projects/{pid}/overview')
        ov_data = ov_resp.json()
        print('Overview import_summary:')
        print(json.dumps(ov_data.get('import_summary'), indent=2))

        # Cleanup
        await client.delete(f'/api/v1/projects/{pid}')

if __name__ == '__main__':
    asyncio.run(run_trace())
