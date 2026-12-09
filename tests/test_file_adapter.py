from hashlib import sha256
from proofgap.file_adapter import verify_digest

def test_digest(tmp_path):
    root=tmp_path/'root'
    root.mkdir()
    (root/'a').write_bytes(b'hello')
    (tmp_path/'outside').write_bytes(b'hello')
    digest=sha256(b'hello').hexdigest()
    def check(path, expected=digest, limit=100):
        return verify_digest(root,path,expected,'task','file',limit)
    assert check('a').satisfied is True
    assert check('a','0'*64).satisfied is False
    assert check('../outside').satisfied is None
    assert check('missing').satisfied is None
    assert check('a',limit=2).satisfied is None
