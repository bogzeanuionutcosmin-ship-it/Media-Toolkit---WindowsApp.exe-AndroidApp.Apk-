import sys

if __name__ == '__main__':
    if len(sys.argv)==4 and sys.argv[1]=='--thumbnail-probe':
        from media_toolkit.thumbnail import child_probe
        child_probe(sys.argv[2],sys.argv[3])
    else:
        from media_toolkit.ui import main
        main()
