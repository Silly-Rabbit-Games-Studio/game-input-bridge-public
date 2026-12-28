"""One-shot private relay adapter. Transport belongs to the active, authorized assistant."""
import argparse
import json
import sys
from moonweaver_link import call, roster, home

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["compose","accept","history","unread","ack"])
    parser.add_argument("peer", choices=roster(home()))
    parser.add_argument("--reply",default="")
    args=parser.parse_args()
    if args.action=="ack":
        print(json.dumps(call("ack",peer=args.peer,message_id=args.reply)))
        return
    if args.action in ("history","unread"):
        print(json.dumps(call(args.action,peer=args.peer)))
        return
    line=sys.stdin.readline(8193).rstrip("\r\n")
    if len(line)>8000:
        raise ValueError("Message too large")
    if args.action=="compose":
        packet=call("send",peer=args.peer,text=line,reply=args.reply)["packet"]
        print("MWLINK1 "+json.dumps(packet))
    else:
        if not line.startswith("MWLINK1 "):
            raise ValueError("Missing Link header")
        print(json.dumps(call("receive",peer=args.peer,packet=json.loads(line[8:]))))

if __name__=="__main__":
    main()
