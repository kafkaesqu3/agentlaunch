user: "i dont want to leak agent names in git commits."
Test failure before fix: AssertionError: 'david <[REDACTED:pii:email]> david <[REDACTED:pii:email]>' != 'Host Person <[REDACTED:pii:email]> Host Person <[REDACTED:pii:email]>'
KeyError: 'workspaces' from python3 -c 'import json,sys,os; print(next(i["name"] for i in json.load(sys.stdin) if os.environ["T"]+"/main" in i["workspaces"]))'