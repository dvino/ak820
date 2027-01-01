"""Interleaved key and encoder input, USB traffic and LED frames, on C52."""
import hashlib
import json
from pathlib import Path
import sys
HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0,str(ROOT/'audits/ak820-ralloc-20270101'))
from rgb_usb import MODES, INPUTS, sample, emitted, config, sha, require

STABLE = 'f3e8c497a798fae2c953a73a880b589edf70401cd07cb5a23fcffa872cd32786'
COMPACT = '73d5c58bce5cd5642577c73bd37ec47b35dd765422cb8237e6a36ab6820e6c98'
CANDIDATE = '812c84353b2756f1739bf905368555fb204f5fa1821d396c11d1138e93cef82b'

def run(stable, compact, candidate, out):
    out.mkdir()
    sim=config.validate_tools(ROOT/'toolchains/sdcc-4.6.0')/'bin/s51'
    images=[stable,compact,candidate]
    identities=[STABLE, COMPACT, CANDIDATE]
    instances=[]
    for i,build in enumerate(images):
        require(sha(build/'ajazz_ak820_vial.ihx')==identities[i], 'Wrong image')
        stack=json.loads((build/'runtime-stack.json').read_text())
        require(stack['identity']['ihx_sha256']==identities[i], 'Wrong stack evidence')
        for path,digest in stack['identity']['listing_sha256'].items():
            require(sha(build/path)==digest, 'Linked listing differs '+path)
        instances.append(emitted.Firmware(build,sim,out/str(i)))
    scenarios={}
    for mode in MODES:
        for action in INPUTS:
            observations={}
            for i in [0,1,2,2,1,0]:
                times, frames, stack = sample(instances[i],mode,action)
                row=(times,frames,stack)
                require(observations.setdefault(i,row)==row, 'C52 repeat drift')
            a,b,c=observations.values()
            require(a[1]==b[1]==c[1] and a[0].keys()==b[0].keys()==c[0].keys(), 'USB or LED mismatch')
            scenarios[mode+'-'+action]=dict(dma=hashlib.sha256(b''.join(a[1].values())).hexdigest(),
                frames=len(a[1]), stack=[r[2] for r in observations.values()],
                cycles={k:[r[0][k] for r in observations.values()] for k in a[0]})
    results=dict(ihx=identities,unit='C52 machine cycles',order=[0,1,2,2,1,0],simulator=sha(sim),
                 scenarios=scenarios,hardware_validated=False,runner=sha(Path(__file__)))
    (out/'measurements.json').write_bytes(config.canonical(results))
    for index in (0,1):
        times=[(s,k,v[index],v[2]) for s,data in scenarios.items() for k,v in data['cycles'].items()]
        slower=[r for r in times if r[3]>r[2]]
        print(index,len(times),sum(r[3]<r[2] for r in times),len(slower),slower[:8],sum(r[2] for r in times),sum(r[3] for r in times))
if __name__ == '__main__':
    run(*map(Path,sys.argv[1:]))
