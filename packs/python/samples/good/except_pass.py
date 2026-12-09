import logging

def g():
    try:
        return 1
    except OSError:
        logging.exception("g failed")
        raise
