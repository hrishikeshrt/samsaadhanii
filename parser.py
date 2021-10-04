#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Samsaadhanii DependencyParser Class

Perform dependency parse using a local installation of Samsaadhanii
"""

###############################################################################

__author__ = "Hrishikesh Terdalkar"
__version__ = "2021.10.04.beta"

###############################################################################

import os
import json
import time
import shutil
import random
import signal
import logging
import subprocess

from indic_transliteration import sanscript
from indic_transliteration.sanscript import transliterate

###############################################################################

logger = logging.getLogger(__name__)

###############################################################################


def timeout_handler(signum, frame):
    raise TimeoutError("Time limit exceeded.")


if hasattr(signal, "SIGALRM"):
    signal.signal(signal.SIGALRM, timeout_handler)
    alarm = signal.alarm
else:
    def alarm(x): return x

###############################################################################
# Functions


def parse_morphological_analysis(table_file):
    """Parse Morphological Analysis File"""
    try:
        with open(table_file, encoding='utf-8') as f:
            morph_text = f.read().strip()
    except FileNotFoundError:
        logger.error(f"File not found: '{table_file}'")
        return []

    analyses = [line.split('\t')
                for line in morph_text.split('\n')
                if line.strip()][1:]
    sentence_analysis = []
    for analysis in analyses:
        if len(analysis) < 7:
            analysis += [''] * (7 - len(analysis))
        _analysis = {
            'anv_id': int(analysis[0]),
            'word': analysis[1],
            'root': '',
            'sandhied': analysis[3],
            'morph': [],
            '_morph': analysis[4].split('/') if analysis[4] else [],
            '_context': analysis[5].split('/') if analysis[5] else [],
            'kaaraka': analysis[6].split(';') if analysis[6] else []
        }
        if '{' in _analysis['_morph'][0]:
            root, analysis = _analysis['_context'][0].split('{')
            _analysis['root'] = root
            _analysis['morph'] = analysis.split('}')[0].split(';')

        sentence_analysis.append(_analysis)

    return sentence_analysis


def parse_solutions(solutions_file, words_file, graph_file):
    with open(words_file, encoding='utf-8') as f:
        words = [
            line.split('\t')[2]  # prepare_output(line.split('\t')[2])
            for line in f.read().split('\n') if line
        ]

    try:
        with open(graph_file, encoding='utf-8') as f:
            lines = [line.split()
                     for line in f.read().split('\n')
                     if line.strip()]

        karaka_names = {
            line[2]: line[5].replace('#', '') for line in lines
        }
    except Exception:
        pass

    complete_solutions = 0
    partial_solutions = 0
    solutions = []
    with open(solutions_file, encoding='utf-8') as f:
        current_solution = {}
        for line in f.read().split('\n'):
            if not line.strip():
                continue
            if 'Total Complete Solutions=' in line:
                complete_solutions = int(line.split('=')[1].strip())
                solution_type = 'complete'
                continue
            if 'Total Partial Solutions=' in line:
                partial_solutions = int(line.split('=')[1].strip())
                solution_type = 'partial'
                continue
            elif 'Solution:' in line:
                current_solution['id'] = int(line.split(':')[1].strip())
                current_solution['type'] = solution_type
                current_solution['edges'] = []
                continue
            elif 'Cost =' in line:
                current_solution['cost'] = int(line.split('=')[1].strip())
                solutions.append(current_solution)
                current_solution = {}
                continue
            else:
                row = line.replace('(', '').replace(')', '').split(',')
                scheme = ['dst', 'unk_1', 'label', 'src', 'unk_2']
                fields = dict(zip(scheme, row))
                src = int(fields['src']) + 1
                dst = int(fields['dst']) + 1
                label = karaka_names.get(fields['label'], fields['label'])
                if label.isdigit():
                    logger.debug(f'{label}, {dst}')
                current_solution['edges'].append([
                    src, label, dst  # prepare_output(label)
                ])

    result = {}
    result['num_complete_solutions'] = complete_solutions
    result['num_partial_solutions'] = partial_solutions
    result['solutions'] = solutions
    result['words'] = words

    return result


def parse_dependency_relations(graph_file, table_file):
    relations = []
    try:
        with open(graph_file, encoding='utf-8') as f:
            graph_text = f.read().strip()
    except FileNotFoundError:
        logger.error(f"File not found: '{graph_file}'")
        return relations

    analysis = parse_morphological_analysis(table_file)

    lines = [
        line.split() for line in graph_text.split('\n') if line.strip()
    ]
    for words in lines:
        src_idx = int(words[3]) - 1
        dst_idx = int(words[0]) - 1
        src_morph_idx = int(words[4]) - 1
        dst_morph_idx = int(words[1]) - 1
        try:
            relations.append({
                'src': analysis[src_idx]['word'],
                'relation': words[-2].replace('#', ''),
                # prepare_output(words[-2].replace('#', ''))
                'dst': analysis[dst_idx]['word'],
                'src_morph': analysis[src_idx]['_morph'][src_morph_idx],
                'dst_morph': analysis[dst_idx]['_morph'][dst_morph_idx],
                'relation_id': words[2],
                'reference': words[-1]
            })
        except IndexError:
            logger.warning(
                f"src_idx = {src_idx}, src_morph_idx = {src_morph_idx}"
            )
            logger.warning(
                f"dst_idx = {dst_idx}, dst_morph_idx = {dst_morph_idx}"
            )
            logger.warning(f"#(Analyses): {len(analysis)}")

    return relations

###############################################################################


class DependencyParser:
    """Samsaadhanii Dependency Parser"""
    SCHEMES = [sanscript.DEVANAGARI, sanscript.WX, sanscript.ITRANS,
               sanscript.HK, sanscript.VELTHUIS, sanscript.IAST]
    TEXT_TYPES = ['Prose', 'Vedic', 'Sloka']

    def __init__(self, scl_path, tmp_path):
        self.logger = logging.getLogger(
            f'{__name__}.{self.__class__.__name__}'
        )
        self.sent_id = int(random.random() * 5000)
        self.last_id = None
        self.scl_path = scl_path
        self.tmp_path = tmp_path
        self.input_scheme = sanscript.DEVANAGARI
        self.internal_scheme = sanscript.WX
        self.text_type = 'Prose'
        self.log = {}
        self.answer_log = {}

        # TODO Wrap in try: except:
        paths_file = os.path.join(self.scl_path, 'paths.sh')
        with open(paths_file, encoding='utf-8') as f:
            paths = [line.split('=') for line in f.read().split('\n') if line]
            paths = dict(paths)

        self.ltp_path = paths['LTPROCBIN']
        self.dot_path = paths['GraphvizDot']

    # ----------------------------------------------------------------------- #

    def run_parser(self, sent, sent_id=None, timeout=90, lazy=True):
        """
        Run samsaadhanii parser for a sentence in 'WX' encoding scheme

        Parameters
        ----------
        sent : string
            Sanskrit sentence in WX encoding scheme
        sent_id : string
            Sentence ID (directory-friendly)
            TODO: Add a validity check
        timeout : int
            Timeout in seconds
        lazy : bool
            Load results if already present instead of running again
        """
        if sent_id is None:
            self.sent_id += 1
            sent_id = self.sent_id
        sent_id = str(sent_id)
        # Caution: Can't replace with self.infer_id() because that uses last_id

        sent = sent.strip()
        aborted = False
        self.log[sent_id] = {
            'scheme': self.input_scheme,
            'sentence': sent,
        }

        # ------------------------------------------------------------------- #
        # Run (if required)

        sent_dir = self.get_sentence_dir(sent_id)
        meta_file = os.path.join(sent_dir, 'meta.json')

        if os.path.isdir(sent_dir) and not lazy:
            shutil.rmtree(sent_dir)

        if not os.path.isdir(sent_dir):

            t_start = time.time()
            os.makedirs(sent_dir)
            sent_file = os.path.join(sent_dir, f'wor.{sent_id}')
            with open(sent_file, 'w', encoding='utf-8') as f:
                f.write(self.prepare_input(sent) + '\n')

            alarm(timeout)
            try:
                subprocess.run([
                    os.path.join(
                        self.scl_path,
                        'SHMT', 'prog', 'shell', 'callmtshell.pl'
                    ),
                    self.tmp_path,
                    self.scl_path,
                    self.dot_path,
                    self.prepare_input(sent),
                    'WX',
                    # encoding
                    # ['VH', 'KH', 'SLP', "Itrans', 'Unicode', 'IAST']
                    # Note: Devanagari is "Unicode"
                    # Transliteration: {scl_path}/converters/convert.pl
                    # Unicode does not work
                    # It is safer to convert to "WX" scheme and pass
                    sent_id,
                    'DEV',      # script ['DEV', 'IAST', 'VH']
                    'NO',       # sandhi
                    'UoHyd',    # morph ['UoHyd', 'GH']:
                    'Full',     # parser ['NO', 'Partial', 'Full']
                    self.text_type,
                    self.ltp_path
                ])
            except TimeoutError:
                self.logger.error("TimeoutError")
                aborted = True
                success = False

            alarm(0)

            t_finish = time.time()
            t_total = t_finish - t_start

            meta = {
                'abort': aborted,
                'runtime': t_total
            }
            with open(meta_file, 'w', encoding='utf-8') as f:
                json.dump(meta, f)

            if not aborted:
                self.logger.info(
                    f"Sentence ID '{sent_id}' completed in {t_total} seconds."
                )
                self.logger.info(f"Output saved to '{sent_dir}'.")
            else:
                self.logger.error(
                    f"Sentence id '{sent_id}' aborted after {t_total} seconds."
                )
        else:
            self.logger.info("Sentence ID already exists.")
            if os.path.isfile(meta_file):
                with open(meta_file, encoding='utf-8') as f:
                    meta = json.load(f)
            else:
                meta = {
                    'abort': None,
                    'runtime': None
                }

        # ------------------------------------------------------------------- #

        self.log[sent_id].update(meta)
        self.last_id = sent_id

        success = self.process_output(sent_id)
        self.log[sent_id].update({
            'success': success,

        })
        self.logger.info(f'Parse {"successful" if success else "failed"}.')

        return sent_id

    # ----------------------------------------------------------------------- #

    def bulk_input(self, sentences):
        ids = []
        if isinstance(sentences, list):
            for sentence in sentences:
                ids.append(self.run_parser(sentence))
        if isinstance(sentences, dict):
            for sent_id, sentence in sentences.items():
                ids.append(self.run_parser(sentence, sent_id=sent_id))
        return ids

    # ----------------------------------------------------------------------- #

    def process_output(self, sent_id=None):
        """Process output and log the results"""
        sent_id = self.infer_id(sent_id)
        answer, success = self.interpret_output(sent_id)
        sentence = answer['sentence']
        analysis = answer['morph']
        relations = answer['relations']
        total = len(analysis)
        missing_analysis = [_wa['word'] for _wa in analysis
                            if not _wa['morph']]
        nodes = [_e[x] for _e in relations for x in ['src', 'dst']]
        missing_nodes = [_wa['word'] for _wa in analysis
                         if _wa['word'] not in nodes]

        for edge in relations:
            relation = edge['relation'].replace('#', '')
            edge['relation'] = transliterate(
                relation, self.internal_scheme, self.input_scheme
            )

        self.answer_log[sent_id] = {
            'id': sent_id,
            'sentence': sentence,
            'morphological_analysis': analysis,
            'directed_edges': relations,
            'success': success,
            'analysis_stats': f"{total - len(missing_analysis)}/{total}",
            'missing_analysis': missing_analysis,
            'missing_nodes': missing_nodes,
            'node_stats': f"{total - len(missing_nodes)}/{total}"
        }

        return success

    def interpret_output(self, sent_id=None):
        """
        Interpret the output of the parser the given sentence id

        Parameters
        ----------
        sent_id : string
            Unique sentence ID
            This should be a valid ID of sentence for which the parser has
            already produced output.

        Returns
        -------
        answer : string
            contents of "table.csv" generated by the parser
        success : bool
            returns True if the parse tree was successfully formed
        """
        sent_id = self.infer_id(sent_id)
        sent_dir = self.get_sentence_dir(sent_id)
        sent_file = os.path.join(sent_dir, f'wor.{sent_id}')
        svg_file = os.path.join(sent_dir, '1.1.svg')

        morph = self.get_morphological_analysis(sent_id)
        solutions = self.parse_solutions(sent_id)
        relations = self.parse_dependency_relations(sent_id)

        with open(sent_file, encoding='utf-8') as f:
            line = f.read().strip()

        # error_file = os.path.join(sent_dir, f'err{sent_id}')
        # with open(error_file, encoding='utf-8', errors='ignore') as f:
        #     errors = f.read().strip()

        success = os.path.isfile(svg_file)
        answer = {
            'sentence': self.prepare_output(line),
            'morph': morph,
            'solutions': solutions,
            'relations': relations
        }

        return answer, success

    # ----------------------------------------------------------------------- #

    def get_morphological_analysis(self, sent_id=None):
        """Get Morphological Analysis"""
        sent_id = self.infer_id(sent_id)
        sent_dir = self.get_sentence_dir(sent_id)
        table_file = os.path.join(sent_dir, 'table.csv')
        return parse_morphological_analysis(table_file)

    def parse_dependency_relations(self, sent_id=None):
        sent_id = self.infer_id(sent_id)
        sent_dir = self.get_sentence_dir(sent_id)
        graph_file = os.path.join(sent_dir, 'parser_files', 'graph.txt')
        relations = []
        try:
            with open(graph_file, encoding='utf-8') as f:
                graph_text = f.read().strip()
        except FileNotFoundError:
            self.logger.error(f"File not found: '{graph_file}'")
            return relations

        analysis = self.get_morphological_analysis(sent_id)
        lines = [
            line.split() for line in graph_text.split('\n') if line.strip()
        ]
        for words in lines:
            src_idx = int(words[3]) - 1
            dst_idx = int(words[0]) - 1
            src_morph_idx = int(words[4]) - 1
            dst_morph_idx = int(words[1]) - 1
            try:
                relations.append({
                    'src': analysis[src_idx]['word'],
                    'relation': self.prepare_output(
                        words[-2].replace('#', '')
                    ),
                    'dst': analysis[dst_idx]['word'],
                    'src_morph': analysis[src_idx]['_morph'][src_morph_idx],
                    'dst_morph': analysis[dst_idx]['_morph'][dst_morph_idx],
                    'relation_id': words[2],
                    'reference': words[-1]
                })
            except IndexError:
                self.logger.warning(
                    f"src_idx = {src_idx}, src_morph_idx = {src_morph_idx}"
                )
                self.logger.warning(
                    f"dst_idx = {dst_idx}, dst_morph_idx = {dst_morph_idx}"
                )
                self.logger.warning(f"#(Analyses): {len(analysis)}")

        return relations

    # ----------------------------------------------------------------------- #

    def parse_solutions(self, sent_id=None):
        sent_id = self.infer_id(sent_id)
        sent_dir = self.get_sentence_dir(sent_id)
        parser_dir = os.path.join(sent_dir, 'parser_files')
        solutions_file = os.path.join(parser_dir, 'parseop1.txt')
        words_file = os.path.join(parser_dir, 'morph1.out')
        graph_file = os.path.join(parser_dir, 'graph.txt')

        # parse_solutions(solutions_file, words_file, graph_file)

        with open(words_file, encoding='utf-8') as f:
            words = [
                self.prepare_output(line.split('\t')[2])
                for line in f.read().split('\n') if line
            ]

        try:
            with open(graph_file, encoding='utf-8') as f:
                lines = [line.split()
                         for line in f.read().split('\n')
                         if line.strip()]

            karaka_names = {
                line[2]: line[5].replace('#', '') for line in lines
            }
        except Exception:
            pass

        complete_solutions = 0
        partial_solutions = 0
        solutions = []
        with open(solutions_file, encoding='utf-8') as f:
            current_solution = {}
            for line in f.read().split('\n'):
                if not line.strip():
                    continue
                if 'Total Complete Solutions=' in line:
                    complete_solutions = int(line.split('=')[1].strip())
                    solution_type = 'complete'
                    continue
                if 'Total Partial Solutions=' in line:
                    partial_solutions = int(line.split('=')[1].strip())
                    solution_type = 'partial'
                    continue
                elif 'Solution:' in line:
                    current_solution['id'] = int(line.split(':')[1].strip())
                    current_solution['type'] = solution_type
                    current_solution['edges'] = []
                    continue
                elif 'Cost =' in line:
                    current_solution['cost'] = int(line.split('=')[1].strip())
                    solutions.append(current_solution)
                    current_solution = {}
                    continue
                else:
                    row = line.replace('(', '').replace(')', '').split(',')
                    scheme = ['dst', 'unk_1', 'label', 'src', 'unk_2']
                    fields = dict(zip(scheme, row))
                    src = int(fields['src']) + 1
                    dst = int(fields['dst']) + 1
                    label = karaka_names.get(fields['label'], fields['label'])
                    if label.isdigit():
                        self.logger.debug(f'{label}, {dst}')
                    current_solution['edges'].append([
                        src, self.prepare_output(label), dst
                    ])

        result = {}
        result['num_complete_solutions'] = complete_solutions
        result['num_partial_solutions'] = partial_solutions
        result['solutions'] = solutions
        result['words'] = words

        return result

    # ----------------------------------------------------------------------- #

    def set_id(self, sent_id):
        """
        Set a numeric sentence ID

        NOTE:
        * In general, a sentence ID is a string, however for internal
          management and auto-increment etc, it should be an integer
        * Parser can be run by explicitly providing a sentence ID, in which
          case internal ID is ignored (for that sentence)
        * TODO: Think about using md5sum to calculate IDs
        """
        self.sent_id = int(sent_id)

    def infer_id(self, sent_id=None, validate=False):
        if not sent_id:
            if self.last_id is None:
                self.logger.error("No sentence has been parsed yet.")
                return None
            return str(self.last_id)
        else:
            sent_id = str(sent_id)
            if validate:
                if sent_id in self.log:
                    return sent_id
                else:
                    self.logger.error("Invalid sentence ID.")
                    return None
            return sent_id

    # ----------------------------------------------------------------------- #

    def set_scheme(self, scheme):
        if scheme.lower() in self.SCHEMES:
            self.input_scheme = scheme.lower()
            self.logger.info(f"Set input scheme to '{scheme.lower()}'.")
            return True
        self.logger.warning(f"Invalid scheme: '{scheme}'")
        return False

    def set_text_type(self, text_type):
        if text_type.title() in self.TEXT_TYPES:
            self.text_type = text_type.title()
            self.logger.info(f"Set text-type to '{text_type.title()}'.")
            return True
        self.logger.warning(f"Invalid text_type: '{text_type}'")
        return False

    # ----------------------------------------------------------------------- #

    def get_sentence_dir(self, sent_id=None):
        sent_id = self.infer_id(sent_id)
        return os.path.join(self.tmp_path, f'tmp_in{sent_id}')

    def prepare_output(self, output_line):
        if self.input_scheme != self.internal_scheme:
            return transliterate(
                output_line, self.internal_scheme, self.input_scheme
            )
        return output_line

    def prepare_input(self, input_line):
        if self.input_scheme != self.internal_scheme:
            return transliterate(
                input_line, self.input_scheme, self.internal_scheme
            )
        return input_line

    # ----------------------------------------------------------------------- #

    def save_output(self, /, sent_id=None, output_path=''):
        """Save the output"""
        sent_id = self.infer_id(sent_id)
        if not output_path:
            self.logger.error("Error: no output path provided.")
        else:
            if not os.path.isdir(output_path):
                os.makedirs(output_path)
                self.logger.info(f"Created directory '{output_path}'.")

            sent_dir = self.get_sentence_dir(sent_id)
            files = [
                f'in{sent_id}', f'in{sent_id}_trnsltn', f'in{sent_id}.html'
            ]
            shutil.copytree(sent_dir, output_path)
            for file in files:
                shutil.copyfile(os.path.join(self.tmp_path, file),
                                os.path.join(output_path, file))

    # ----------------------------------------------------------------------- #

    def __repr__(self):
        params = {
            'input_scheme': self.input_scheme,
            'base_dir': self.scl_path,
            'tmp_dir': self.tmp_path,
        }
        repr_params = ', '.join([f'{k}="{v}"' for k, v in params.items()])
        return f'{self.__class__.__name__}({repr_params})'

###############################################################################


def main():
    import tempfile

    home_dir = os.path.expanduser('~')
    tmp_dir = tempfile.gettempdir()

    scl_path = os.path.join(home_dir, 'git', 'samsaadhanii', 'scl')
    tmp_path = os.path.join(tmp_dir, 'SCL_DIR')

    S = DependencyParser(scl_path, tmp_path)
    return locals()

###############################################################################


if __name__ == '__main__':
    locals().update(main())

###############################################################################
