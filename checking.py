import sys
import re
import time
from WalkUpTools import date, Hash

def out_log(text): print(f'{date.now()} {text}');time.sleep(0.02)

out_log('[INIT/READ] Reading metadata : file_name...')

file_name = 'file name'   # sys.argv[1]

out_log('[INIT/READ] Readed metadata : file_name!')
out_log(f'[INIT/DATA] Geted result : \'{file_name}\'.')
out_log('[INIT/READ] Reading metadata : file_type...')

file_type = 'txt'   # sys.argv[2]

out_log('[INIT/READ] Readed metadata : file_type!')
out_log(f'[INIT/DATA] Geted result : \'{file_type}\'.')
out_log('[INIT/READ] Reading metadata : file_content...')

file_content = 'content'    # sys.argv[3]

out_log('[INIT/READ] Readed metadata : file_content!')
out_log(f'[INIT/DATA] Geted result : \'{file_content}\'.')

time.sleep(1)

class txt_checker:
    def __init__(self, file_name, file_content, file_code="utf-8"):
        out_log('[INFO/TCR] start checking the file...')

        out_log('[INFO/TCR] Initing metadata...')
        out_log('[INIT/TCR] Initing metadata : file_name...')
        self.file_name = file_name
        out_log('[INIT/TCR] Inited metadata : file_name!')
        out_log('[INIT/TCR] Initing metadata : file_code...')
        self.file_code = file_code
        out_log('[INIT/TCR] Inited metadata : file_code!')
        out_log('[INIT/TCR] Initing metadata : file_name...')
        self.file_content = file_content
        out_log('[INIT/TCR] Inited metadata : file_content!')
        out_log('[INFO/TCR] Inited metadata!')

        # bool 1 word case. bool 2 number case. bool 3 symbol case. string 4 security.
        out_log('[INIT/TCR] Initing result metadata...')
        out_log('[INIT/TCR] Initing metadata : \'checking_file_name_result\'...')
        self.checking_file_name_result = ["unknown", "unknown", "unknown", "unknown"]
        out_log('[INIT/TCR] Inited metadata : \'checking_file_name_result\'!')
        out_log(f'[INFO/TCR] Inited data : {self.checking_file_name_result}')
        out_log('[INIT/TCR] Initing metadata : \'checking_file_content_result\'...')
        self.checking_file_content_result = False
        out_log('[INIT/TCR] Inited metadata : \'checking_file_content_result\'!')
        out_log(f'[INFO/TCR] Inited data : {self.checking_file_content_result}')

    def checking_file_name(self):
        out_log('[INFO/TCR] Start checking file name...')
        out_log('[INIT/TCR] Initing metadata : \'file_name_label\'...')
        file_name_label = list(self.file_name)
        out_log('[INIT/TCR] Inited metadata : \'file_name_label\'!')
        out_log(f'[INFO/TCR] Inited data : {file_name_label}')
        out_log('[INFO/TCR] Start traverse the file name...')
        for c in self.file_name:
            out_log(f'[INFO/TCR] Checking \'{c}\'... SHA256 : {Hash.bit(c, ['256'])}')
            file_name_label[file_name_label.index(c)] = re.compile(r'^[\u4e00-\u9fa5a-zA-Z0-9!]+$')
            out_log(f'[INFO/TCR] Checked \'{c}\'... Geted data : {re.compile(r"^[\u4e00-\u9fa5a-zA-Z0-9!]+$")}.')
            out_log('[INFO/TCR] Updated file_name_label.')
        out_log('[INFO/TCR] Traversed the file name!')
        out_log('[INFO/TCR] Checked file name!')
a = txt_checker(file_name, file_content)
a.checking_file_name()