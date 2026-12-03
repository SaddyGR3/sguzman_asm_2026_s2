"""Metricas de cada corrida de un serial.txt contra la recta comun de 6 s (solo ref > 300 RPM).
Uso: python3 metricas_bloque.py serial.txt"""
import math,sys
p=sys.argv[1]; runs=[];cur=None;n0=None
for l in open(p):
    f=l.strip().split(',')
    if l.startswith('#EVENT') and f[2] in('ENSAYO_FIJO_INICIO','ENSAYO_PID_INICIO'):
        cur={'tipo':'FIJO' if 'FIJO' in f[2] else 'PID','id':f[3],'rows':[],'serv':[]};runs.append(cur)
    elif cur and l.startswith('#EVENT') and f[2]=='RPM_INICIAL_X100': cur['n0']=int(f[3])/100
    elif cur and l.startswith('#EVENT') and f[2]=='SERVO_CMD': cur['serv'].append(int(f[3]))
    elif cur and l.startswith('#EVENT') and ('FIN' in f[2]): cur['fin']=f[2]; cur=None
    elif cur and l.startswith('#DIAG') and f[12] in('FIJO','PID'):
        cur['rows'].append((int(f[14])/1000, None if f[3]=='nan' else float(f[3])))
for r in runs:
    n0=r['n0']; ref=lambda t: max(0,n0*(1-t/6))
    v=[(t,n) for t,n in r['rows'] if n is not None]
    sel=[(n-ref(t)) for t,n in v if ref(t)>300]
    rmse=math.sqrt(sum(e*e for e in sel)/len(sel)); iae=sum(abs(e) for e in sel)*0.1
    bias=sum(sel)/len(sel)
    tlast=max(t for t,n in v)
    mov=sum(abs(a-b) for a,b in zip(r['serv'][1:],r['serv'][:-1]))
    print(r['tipo'],r['id'],'RMSE',round(rmse,1),'IAE',round(iae),'sesgo',round(bias,1),'ult_lect',tlast,'servo_mov',mov,r.get('fin'))
