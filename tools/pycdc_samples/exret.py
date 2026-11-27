def s1(code):
    try:
        compile(code, '', 'exec')
        return ''
    except SyntaxError as err:
        return err.text

def s2(code, f):
    try:
        f(code)
    except SyntaxError as err:
        f(err)
    return 1

def s3(code, f):
    try:
        f(code)
    except SyntaxError as err:
        if err:
            return err.text
        f(err)
    return 1
