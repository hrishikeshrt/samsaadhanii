#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Command Line Interface for Samsaadhanii Parser in the form of REPL
"""

###############################################################################

__author__ = "Hrishikesh Terdalkar"
__version__ = "2021.08.20"

###############################################################################
# TODO: Consider shifting to cmd2

import os
import cmd
import json
import glob
import logging
try:
    import readline
except ImportError:
    readline = None

import pandas as pd

from .parser import DependencyParser

###############################################################################


class BasicShell(cmd.Cmd):
    def emptyline(self):
        pass

    # a line beginning with '!' is dispatched to the method do_shell()
    def do_shell(self, commad):
        """Execute shell commands"""
        os.system(commad)

    def do_exit(self, arg):
        """Exit the shell"""
        print("Bye")
        return True

    # do_EOF corresponds to Ctrl + D
    do_EOF = do_exit


###############################################################################


class ParserShell(BasicShell):
    intro = f"Sanskrit Dependency Parser ({__version__})"
    desc = "Type any sentence in a valid input scheme to parse it. " \
           " (help or ? for list of options)"
    prompt = "(parser) "

    def __init__(
        self, scl_path, tmp_path,
        history_file='~/.scl_history', history_size=1000
    ):

        super(self.__class__, self).__init__()
        self.debug = False

        # History
        self.history_file = os.path.expanduser(history_file)
        self.history_size = history_size

        # Paths
        self.scl_path = scl_path
        self.tmp_path = tmp_path
        self.timeout = 90
        self.parser = DependencyParser(self.scl_path, self.tmp_path)

        # Setup Logging
        self.logger = logging.getLogger(f'{self.__class__.__name__}')

        self.logger.addHandler(logging.StreamHandler())
        self.logger.setLevel(logging.INFO)

        self.parser.logger.addHandler(logging.StreamHandler())
        self.parser.logger.setLevel(logging.INFO)

    # ----------------------------------------------------------------------- #
    # Persistent History

    def preloop(self):
        if readline and os.path.exists(self.history_file):
            readline.read_history_file(self.history_file)

    def postloop(self):
        if readline:
            readline.set_history_length(self.history_size)
            readline.write_history_file(self.history_file)

    # ----------------------------------------------------------------------- #
    # Sentence ID

    def do_setid(self, sent_id):
        self.parser.sent_id = sent_id
        print(f"Sentence ID: {sent_id}")

    # ----------------------------------------------------------------------- #
    # Timeout

    def do_timeout(self, timeout):
        # NOTE: Consider if this should be a global option for
        # SamsaadhaniiDependencyParser()
        if timeout:
            self.timeout = int(timeout)
        print(f"Timeout: {self.timeout} seconds")

    # ----------------------------------------------------------------------- #
    # Debug Mode

    def do_debug(self, arg):
        """Turn debug mode on/off"""
        if arg.lower() in ["true", "on", "yes"]:
            self.debug = True
            self.logger.setLevel(logging.DEBUG)
            self.parser.logger.setLevel(logging.DEBUG)
        if arg.lower() in ["false", "off", "no"]:
            self.debug = False
            self.logger.setLevel(logging.INFO)
            self.parser.logger.setLevel(logging.INFO)
        print(f"Debug: {self.debug}")

    # ----------------------------------------------------------------------- #
    # Text Type - Prose, Vedic, Sloka

    def complete_text_type(self, text, line, begidx, endidx):
        return [
            tt for tt in self.parser.TEXT_TYPES if tt.startswith(text)
        ]

    def do_text_type(self, text_type):
        """Set text type"""
        if not text_type:
            print(f"Text-type: {self.parser.text_type}")
        else:
            if not self.parser.set_text_type(text_type):
                self.logger.info(
                    f"Valid text-types: {self.parser.TEXT_TYPES}"
                )

    # ----------------------------------------------------------------------- #
    # Input Transliteration Scheme

    def complete_scheme(self, text, line, begidx, endidx):
        return [
            sch for sch in self.parser.SCHEMES if sch.startswith(text)
        ]

    def do_scheme(self, scheme):
        """Change the input transliteration scheme"""
        if not scheme:
            print(f"Input scheme: {self.parser.input_scheme}")
        else:
            if not self.parser.set_scheme(scheme):
                self.logger.info(f"Valid schemes: {self.parser.SCHEMES}")

    # ----------------------------------------------------------------------- #
    # Visualize Output

    def do_tree(self, sent_id, viewer='xdg-open'):
        """Open the dependency tree with the default image viewer"""
        sent_id = self.parser.infer_id(sent_id, validate=True)
        if sent_id:
            image_file = os.path.join(tmp_path, f'tmp_in{sent_id}', '1.1.svg')
            if not os.path.isfile(image_file):
                print(f"Error: no dependency tree for sentence {sent_id}.")
            else:
                os.system(f"{viewer} {image_file}")

    def do_analysis(self, sent_id):
        """View the morphological analysis of the sentence"""
        sent_id = self.parser.infer_id(sent_id, validate=True)
        if sent_id:
            analysis = self.parser.answer_log[sent_id].get(
                'morphological_analysis', None
            )
            if analysis:
                print("--- Morphological Analysis ---")
                print(json.dumps(analysis, ensure_ascii=False, indent=2))
                print("------------------------------")
            else:
                print("No morphological analysis found.")

    def do_edges(self, sent_id):
        """View the possible directed edges"""
        sent_id = self.parser.infer_id(sent_id, validate=True)
        if sent_id:
            edges = self.parser.answer_log[sent_id].get(
                'directed_edges', None
            )
            if edges:
                print("------- Possible Edges -------")
                print(json.dumps(edges, ensure_ascii=False, indent=2))
                print("------------------------------")
            else:
                print("No edges found.")

    def do_summary(self, sent_id):
        """View summary of the result"""
        sent_id = self.parser.infer_id(sent_id, validate=True)
        if sent_id:
            summary = self.prepare_summary(sent_id)
            print("----------- Summary ----------")
            print(json.dumps(summary, ensure_ascii=False, indent=2))
            print("------------------------------")

    # ----------------------------------------------------------------------- #

    def complete_session_summary(self, text, line, begidx, endidx):
        return self.autocomplete_path(text, line, begidx, endidx)

    def do_session_summary(self, path):
        """Save session summary"""
        summaries = [self.prepare_summary(sent_id)
                     for sent_id in self.parser.answer_log]
        summary = pd.DataFrame.from_dict(summaries).set_index('id')
        print(summary)

        if path:
            if not path.endswith('.xlsx'):
                path = f'{path}.xlsx'
            try:
                summary.to_excel(path)
                self.logger.info(f"Summary has been saved to '{path}'.")
            except Exception:
                self.logger.exception("Could not save the summary.")

    # ----------------------------------------------------------------------- #
    # Input sentences in bulk from a file

    def complete_input(self, text, line, begidx, endidx):
        return self.autocomplete_path(text, line, begidx, endidx)

    def do_input(self, path):
        """
        Load input from a file

        Extensions and File Formats
        ---------------------------

            * `.csv` - two columns sentence_id and text (without headers)
            * `.json` - sentence_id, text as key, value pairs
            * `.json` - a list of sentence text
            * Anything else - a single sentence text on each line
        """
        if not path:
            self.logger.error("No input file provided.")
        else:
            if not os.path.isfile(path):
                self.logger.error(f"File not found. ('{path}')")
            else:
                _, ext = os.path.splitext(path)
                if ext == '.csv':
                    with open(path, encoding='utf-8') as f:
                        sentences = dict([
                            s.split(',', maxsplit=1)
                            for s in f.read().split('\n')
                            if s.strip()
                        ])
                elif ext == '.json':
                    with open(path, encoding='utf-8') as f:
                        sentences = json.load(f)
                else:
                    with open(path, encoding='utf-8') as f:
                        sentences = [
                            s.split(',')
                            for s in f.read().split('\n')
                            if s.strip()
                        ]

                self.logger.info(f"Loaded {len(sentences)} sentences.")
                if isinstance(sentences, list):
                    for sentence in sentences:
                        self.default(sentence)
                if isinstance(sentences, dict):
                    for sent_id, sentence in sentences.items():
                        self.default(sentence, sent_id=sent_id)

    # ----------------------------------------------------------------------- #

    def do_save(self, path):
        """Save the output of all sentences in the current session"""

        for sent_id in self.parser.answer_log:
            self.parser.save_output(sent_id=sent_id, output_path=path)

        self.do_session_summary(f'{path}.summary')
        summary_path = os.path.join(path, 'session_log.json')
        with open(summary_path, 'w', encoding='utf-8') as f:
            json.dump(self.parser.log, f, ensure_ascii=False, indent=2)

    # ----------------------------------------------------------------------- #

    def do_reset(self, line):
        self.parser = DependencyParser(self.scl_path, self.tmp_path)

    # ----------------------------------------------------------------------- #

    def default(self, line, sent_id=None):
        self.parser.run_parser(
            line, sent_id=sent_id, timeout=self.timeout
        )
        self.do_summary(sent_id)
        if self.debug:
            print("---------- Sentence ----------")
            self.do_analysis(sent_id)
            self.do_edges(sent_id)
            print("------------------------------")

    # ----------------------------------------------------------------------- #

    def cmdloop(self, intro=None):
        if intro is None:
            intro = self.intro

        print(intro)
        print(self.desc)
        while True:
            try:
                super(self.__class__, self).cmdloop(intro="")
                break
            except KeyboardInterrupt:
                print("\nKeyboardInterrupt")

    # ----------------------------------------------------------------------- #

    def do_version(self, text):
        print(__version__)

    # ----------------------------------------------------------------------- #

    def process_output(self, sent_id):
        return self.parser.process_output(sent_id)

    def prepare_summary(self, sent_id):
        sent_id = self.parser.infer_id(sent_id, validate=True)
        summary = {}
        if sent_id:
            if sent_id in self.parser.answer_log:
                summary = {k: self.parser.answer_log[sent_id][k]
                           for k in ['id', 'sentence', 'success',
                                     'analysis_stats', 'node_stats',
                                     'missing_analysis', 'missing_nodes']}
            else:
                summary = {k: None
                           for k in ['id', 'sentence', 'success',
                                     'analysis_stats', 'node_stats',
                                     'missing_analysis', 'missing_nodes']}

            summary['abort'] = self.parser.log[sent_id]['abort']
            summary['runtime'] = self.parser.log[sent_id]['runtime']
        return summary

    def autocomplete_path(self, text, line, begidx, endidx):
        """Path autocompletion"""
        before_arg = line.rfind(" ", 0, begidx)
        if before_arg == -1:
            return

        fixed = line[before_arg+1:begidx]  # fixed portion of the arg
        arg = line[before_arg+1:endidx]
        pattern = arg + '*'

        completions = []
        for path in glob.glob(pattern):
            if os.path.isdir(path):
                path = os.path.join(path, '')
            completions.append(path.replace(fixed, "", 1))
        return completions

###############################################################################


if __name__ == '__main__':
    import tempfile

    home_dir = os.path.expanduser('~')
    tmp_dir = tempfile.gettempdir()

    scl_path = os.path.join(home_dir, 'git', 'samsaadhanii', 'scl')
    tmp_path = os.path.join(tmp_dir, 'SCL_DIR')

    ParserShell(scl_path, tmp_path).cmdloop()

###############################################################################
