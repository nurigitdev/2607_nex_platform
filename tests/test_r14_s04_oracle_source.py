from pathlib import Path
import pytest
import os
from scripts.dev.materialize_nsl_oracle import materialize,REVISION,TREE


def reader(*,tree=TREE,member=None,count=65,raw=b'original\n',duplicate=False,mode='100644',kind='blob',extra=0):
    entries=[f'{mode} {kind} {i:040x}\t'+(member if i==0 and member is not None else f'nsl/m{i}.py')for i in range(count)]
    entries += [f'100644 blob {i:040x}\tnsl/resource{i}.json'for i in range(extra)]
    if duplicate:entries.append(entries[0])
    def read(*args):
        if args[0]=='rev-parse':return tree.encode()+b'\n'
        if args[0]=='ls-tree':return ('\0'.join(entries)+'\0').encode()
        assert args[0:2]==('cat-file','blob')
        return raw if args[2]=="0"*40 else b"original\n"
    return read


def test_exact_git_bytes_preserve_crlf_checkout_and_provenance(tmp_path):
    checkout=tmp_path/'checkout';checkout.mkdir();original=checkout/'m0.py';original.write_bytes(b'original\r\n')
    out=tmp_path/'snapshot';r=materialize(checkout,out,read_git=reader())
    assert original.read_bytes()==b'original\r\n'and(out/'nsl/m0.py').read_bytes()==b'original\n'
    assert r['oracle_commit']==REVISION and r['oracle_tree']==TREE and len(r['source_files_sha256'])==65
    assert not r['original_checkout_modified']and(out/'provenance.json').is_file()
    with pytest.raises(ValueError,match='already exists'):materialize(checkout,out,read_git=reader())


@pytest.mark.parametrize('kw',[dict(tree='wrong'),dict(member='../escape.py'),dict(member='/nsl/escape.py'),dict(member='other/module.py'),dict(member='nsl/C:/escape.py'),dict(member='nsl/a\\b.py'),dict(member='nsl/./module.py'),dict(extra=64),dict(duplicate=True),dict(mode='120000'),dict(kind='commit'),dict(count=0),dict(count=64),dict(count=129),dict(raw=b'x'*2_097_153)])
def test_unreviewed_tree_or_inventory_cannot_create_snapshot(tmp_path,kw):
    output=tmp_path/'snapshot'
    with pytest.raises(ValueError):materialize(tmp_path,output,read_git=reader(**kw))
    assert not output.exists()


def test_new_empty_member_is_bounded_and_directory_must_not_be_a_link(tmp_path):
    assert materialize(tmp_path,tmp_path/'empty-sources',read_git=reader(raw=b''))['source_files_sha256']

@pytest.mark.parametrize('size',[1,2_097_151,2_097_152])
def test_source_byte_limit_accepts_boundary_without_checkout_conversion(tmp_path,size):
    out=tmp_path/'snapshot';materialize(tmp_path,out,read_git=reader(raw=b'x'*size));assert(out/'nsl/m0.py').stat().st_size==size

def test_full_inventory_bound_and_dangling_output_link(tmp_path):
    out=tmp_path/'max-snapshot';assert len(materialize(tmp_path,out,read_git=reader(extra=63))['source_files_sha256'])==128
    if os.name!='nt':
        link=tmp_path/'link';link.symlink_to(tmp_path/'missing',target_is_directory=True)
        with pytest.raises(ValueError,match='already exists'):materialize(tmp_path,link,read_git=reader())
