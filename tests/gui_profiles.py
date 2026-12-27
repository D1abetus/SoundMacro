"""Clicks through the profile menu in the real window, with fake audio devices.

Run: xvfb-run python tests/gui_profiles.py
"""
import sys,time,os,json,tempfile
HERE=os.path.dirname(os.path.abspath(__file__))
sys.path[:0]=[HERE+'/fake',os.path.dirname(HERE),HERE]
D=tempfile.mkdtemp(); os.makedirs(D+'/sounds')
from soundmacro import app as A
from soundmacro.engine import write_wav
from test_soundmacro import ding
import tkinter as tk
from tkinter import messagebox,simpledialog
from pynput import keyboard,mouse
old=dict(mode='device',device=dict(name='Speakers (Realtek)',loop=True),window=None,output='Headset (HyperX)',test_mode=True,topmost=False,record_seconds=5.0,
 sounds=[dict(ext='.mp3',enabled=i!=2,threshold=.7+i/50,cooldown=1.,max_len=.5,id=f'id{i}',file=f'f{i}.wav',name=f'fish{i}',steps=[dict(type='key',keys='f')]) for i in range(3)])
for i in range(3): write_wav(f'{D}/sounds/f{i}.wav',ding(500+100*i))
json.dump(old,open(D+'/settings.json','w'))
errs=[];ans=[]
for n in('showinfo','showerror'): setattr(messagebox,n,lambda *a,**k:errs.append(a))
messagebox.askyesno=lambda *a,**k:(print('ask',a),True)[1]
simpledialog.askstring=lambda *a,**k:ans.pop(0)
root=tk.Tk(); ex=[]; root.report_callback_exception=lambda *a:(ex.append(a),__import__('traceback').print_exception(*a))
a=A.App(root,mouse,keyboard,D)
def pump(s):
    e=time.time()+s
    while time.time()<e: root.update(); time.sleep(.01)
def menu(l): a.menu_prof.invoke(l); pump(.3)
pump(1)
assert json.load(open(D+'/settings-before-profiles.json'))==old
assert a.profile['sounds']==old['sounds'] and a.profile['name']=='Default' and a.cfg['output']=='Headset (HyperX)' and a.v_test.get()
assert a.menu_prof.entrycget('Delete','state')=='disabled'
print('req',root.winfo_reqwidth())
ans[:]=['World of Warcraft']; menu('Rename…'); 
ans[:]=['Fishing Planet with a long name']; menu('New profile…'); assert not a.sounds and a.profile['device']==old['device']
write_wav(D+'/sounds/x.wav',ding(900)); a._add_sound('x.wav','bite'); a.cb_dev.current(len(a.devices)-1); a._on_device(); d=a.profile['device']
ans[:]=['world of warcraft']; menu('New profile…'); assert len(errs)==1 and len(a.cfg['profiles'])==2; errs.clear()
ans[:]=[None]; menu('New profile…'); assert len(a.cfg['profiles'])==2
menu('World of Warcraft'); assert [s['id'] for s in a.sounds]==['id0','id1','id2'] and a.cb_dev.get().endswith('Speakers (Realtek)') and len(a.tv_snd.get_children())==3
a.checked={'id0'}; ans[:]=['Copy']; menu('Duplicate…'); assert len(a.sounds)==3 and a.sounds[0]['file']!='f0.wav' and a.sounds[0]['id']!='id0' and a.sounds[0]['steps']==old['sounds'][0]['steps'] and not a.checked
assert len(os.listdir(D+'/sounds'))==7
a.sounds[0]['steps'].append(1); assert len(a.cfg['profiles'][0]['sounds'][0]['steps'])==1; a.sounds[0]['steps'].pop()
root.update(); a.menu_prof.post(a.btn_prof.winfo_rootx(),a.btn_prof.winfo_rooty()+30); a.menu_prof.unpost()
a.toggle(); pump(1); assert a.state=='listening' and a.btn_prof.instate(['disabled']); a.toggle(); pump(1.5); assert a.state=='idle' and a.btn_prof.instate(['!disabled'])
menu('Delete'); assert len(a.cfg['profiles'])==2 and sorted(os.listdir(D+'/sounds'))==['f0.wav','f1.wav','f2.wav','x.wav']
assert a.profile['name'].startswith('Fishing') and a.profile['device']==d and a.sounds[0]['name']=='bite'
a.on_close(); c=A.load_cfg(D+'/settings.json'); assert c==a.cfg; assert json.load(open(D+'/settings-before-profiles.json'))==old
print('errs',errs,ex,'OK')
