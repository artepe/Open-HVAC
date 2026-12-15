"""Read C203 once through the same Service Pro interface. No write operation."""
import argparse,json,time
from pathlib import Path
from c203_rtu import Service

if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("--map-dir",type=Path,required=True)
    p.add_argument("--output",type=Path,required=True)
    p.add_argument("--port",required=True)
    p.add_argument("--unit",type=int,default=10)
    p.add_argument("--all",action="store_true")
    args=p.parse_args()
    service=Service(args.map_dir,args.output)
    try:
        job=service.handle("read",dict(mode="all" if args.all else "quick",unit=args.unit,port=args.port))
        while job["running"]:
            print(job,flush=True)
            time.sleep(2)
            job=service.handle("status",{})
        print(job)
        result=service.handle("result",{"mode":"latest"})
        print({k:v for k,v in result.items() if k not in ("rows","records")})
        if job["error"]: raise SystemExit(1)
    finally:
        service.close()
