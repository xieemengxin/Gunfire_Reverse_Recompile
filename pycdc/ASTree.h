#ifndef _PYC_ASTREE_H
#define _PYC_ASTREE_H

#include "ASTNode.h"
#include <string>

PycRef<ASTNode> BuildFromCode(PycRef<PycCode> code, PycModule* mod);
void print_src(PycRef<ASTNode> node, PycModule* mod, std::ostream& pyc_output);

void decompyle(PycRef<PycCode> code, PycModule* mod, std::ostream& pyc_output);

/* Emit line markers while printing (see emit_line_marker in ASTree.cpp). */
extern bool g_line_markers;

/* Lay out marker-annotated source so statements land on their original lines.
   first_line is the line number the first output line will have. */
std::string shape_source_lines(const std::string& marked, int first_line);

/* Line of the first statement that carries a marker (0 if none). */
int first_marked_line(const std::string& marked);

/* Remove all markers without changing the layout. */
std::string strip_line_markers(const std::string& marked);

#endif
