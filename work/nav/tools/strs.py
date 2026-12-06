import re,sys
n=int(sys.argv[1]); lim=int(sys.argv[2])
for p in sys.argv[3:]:
    d=open(p,'rb').read()
    s=b' | '.join(m.group() for m in re.finditer(rb'[\x20-\x7e]{%d,}'%n,d))
    print('==',p,len(d)); print(s[:lim].decode())
