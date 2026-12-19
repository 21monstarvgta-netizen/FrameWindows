import ctypes as c,struct,sys
sys.path.insert(0,str(__import__("pathlib").Path(__file__).resolve().parent))
import updater
from pathlib import Path
ROOT=Path(__file__).resolve().parent
keys=['P140','P150','P170','PDP155','PDP170']
def choose():
    def word(s):return (s+'\0').encode('utf-16-le')
    buf=struct.pack('<IIHhhhh',0x80C808C0,0,8,0,0,210,183)+bytes(4)+word('FrameWindows · '+updater.version(ROOT))+struct.pack('<H',10)+word('Segoe UI')
    def item(idx,cls,txt,x,y,w,h,style):
        nonlocal buf
        buf+=bytes(-len(buf)%4)+struct.pack('<IIhhhhHHH',0x50000000|style,0,x,y,w,h,idx,65535,cls)+word(txt)+bytes(2)
    item(50,130,'Выберите профиль каркаса',12,9,188,15,0)
    for i,title in enumerate(['P140-25','P150-45','P170-50','PDP 155-45/60','PDP170-50']):
        item(100+i,128,title,12,26+i*25,186,22,65536)
    item(105,128,'Проверить обновление',12,155,102,20,65536)
    item(2,128,'Отмена',117,155,81,20,65536)
    u=c.windll.user32
    @c.WINFUNCTYPE(c.c_ssize_t,c.c_void_p,c.c_uint,c.c_size_t,c.c_ssize_t)
    def callback(hwnd,msg,w,l):
        if msg==0x110:return 1
        if msg==0x10 or (msg==0x111 and (w&65535) in [2,100,101,102,103,104,105]):
            u.EndDialog(c.c_void_p(hwnd),0 if msg==0x10 or (w&65535)==2 else (w&65535)-99)
            return 1
        return 0
    u.GetForegroundWindow.restype=c.c_void_p
    n=u.DialogBoxIndirectParamW(None,c.create_string_buffer(buf),c.c_void_p(u.GetForegroundWindow()),callback,0)
    if n<0:raise OSError('Не удалось открыть выбор профиля')
    return n
if __name__=='__main__':
    try:
        updater.apply_version(updater.HOME,ROOT)
    except Exception as exc:
        updater.message('',0,'Не удалось установить FrameWindows.swp. Закройте редактор макроса и повторите запуск Start.swb. '+str(exc))
        sys.exit(0)
    while True:
        n=choose()
        if n!=6:sys.exit(n+100 if n else 0)
        if updater.update():sys.exit(106)
