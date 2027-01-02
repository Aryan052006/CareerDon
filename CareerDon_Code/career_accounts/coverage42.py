"""Stage 42. Candidate discovery only. No writes or student data."""
import re
from collections import defaultdict
from html import escape

# First label is canonical. Pipes separate alternative spellings.
AREAS = {
"Computing foundations": "Python;SQL;Java;C++;C#;Git;Linux;Data structures;Algorithms;Programming",
"AI and data": "Artificial intelligence|AI;Machine learning|ML;Data science;Deep learning;Generative AI|GenAI;Large language models|LLM|LLMs;Natural language processing|NLP;Computer vision;PyTorch;TensorFlow;Scikit-learn|sklearn;Pandas;NumPy;Statistics;Data visualization|Data visualisation;Data preparation;Model evaluation;Model deployment;Power BI;Tableau;Spark;Kafka",
"Web and mobile": "Web development;HTML|HTML5;CSS|CSS3;JavaScript;TypeScript;React|ReactJS;Django;Node.js|NodeJS;REST API|REST APIs;Spring Boot;Flutter;Kotlin;PostgreSQL;MySQL",
"Cloud and security": "Cloud computing;AWS|Amazon Web Services;Azure;Docker;Kubernetes;DevOps;Cybersecurity|Cyber security;Network security",
"Electronics and telecom": "Embedded systems;Embedded C;Firmware;Microcontrollers|Microcontroller;Arduino;ESP32|ESP-32;Real time operating system|RTOS;Internet of things|IoT;VLSI;Verilog;VHDL;FPGA;PCB design|Printed circuit board design;Signal processing|DSP;MATLAB;Wireless communication;Antennas;Robotics;Edge AI",
"Other engineering sample": "AutoCAD;SolidWorks;Finite element analysis;Computational fluid dynamics;Structural analysis;Building information modelling|Building information modeling|BIM;Power systems;Renewable energy;Process simulation;Instrumentation;Medical imaging;Aerodynamics"
}

def tokens(s):
    return tuple(re.findall(r'[a-z0-9]+(?:[+][+]|#)?',s.casefold()))

def audit(records, selectable, topics):
    index = defaultdict(dict)
    results = {}
    for area, terms in AREAS.items():
        for term in terms.split(';'):
            name,*aliases = term.split('|')
            results[name] = dict(area=area, evidence=[], selectable=[], roles=set())
            for label in [name]+aliases:
                t=tokens(label)
                index[t[0]][t]=name
    def hits(label):
        t=tokens(label)
        return {name for i,w in enumerate(t) for phrase,name in index.get(w,{}).items()
                if t[i:i+len(phrase)]==phrase}
    for group,names in [('focus',selectable),('study',topics)]:
        for label in sorted(set(names)):
            for key in hits(label):
                results[key]['selectable'].append([group,label])
    for i,record in enumerate(records):
        found={}
        for label in [record['label']]+record.get('aliases',[]):
            for key in hits(label):
                found.setdefault(key,label)
        for key,label in found.items():
            r=results[key]
            r['evidence'].append([i,label])
            r['roles'].update((record['source'],link[0]) for link in record['links'])
    for r in results.values():
        r['roles']=len(r['roles'])
        r['status']=('Selectable' if r['selectable'] else 'Linked candidate' if r['roles']
                     else 'Label only' if r['evidence'] else 'No label match')
    return results

def page(results,notes):
    out=['<!doctype html><meta charset="utf-8"><title>CareerDON skill coverage</title>',
         '<style>body{font:16px/1.5 system-ui;color:#163c36;margin:4%}table{border-collapse:collapse;width:100%}td,th{padding:10px;text-align:left;border-bottom:1px solid #ddd}th{background:#deeee8}</style>',
         '<h1>Engineering skill coverage</h1>',escape(notes),
         '<p>Linked candidates need review before use. Counts include separate source occupations. No label match means the search found no matching term in the scanned labels or aliases. Short names can be ambiguous.</p>']
    for area in AREAS:
        out.append('<h2>'+escape(area)+'</h2><table><tr><th>Topic</th><th>Finding</th><th>Linked roles</th><th>Example label</th></tr>')
        for name,r in results.items():
            if r['area']!=area: continue
            example=(r['selectable'] or r['evidence'] or [('', '—')])[0][1]
            out.append('<tr>'+''.join('<td>'+escape(str(x))+'</td>' for x in (name,r['status'],r['roles'],example))+'</tr>')
        out.append('</table>')
    return ''.join(out)
