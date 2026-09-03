from tree_sitter import Parser, Language
import tree_sitter_python as tspython

from app.schemas import Function, Document, Import, Class
from typing import Optional

from tree_sitter import Parser, Language
import tree_sitter_python as tspython


class ParserService:
    def __init__(self):
        python_language = Language(tspython.language())
        python_parser = Parser(python_language)


        self.parsers = {
            ".py": python_parser,
        }

    def traverse(self, node, document,current_class: str | None = None, depth=0):
        # print("  " * depth + node.type)
        child_class = current_class
        if node.type == 'function_definition':
            function = self.extract_function(node, child_class)
            if function:
                document.functions.append(function)
        
        elif node.type == 'class_definition':
            cls = self.extract_class(node)
            if cls:
                document.classes.append(cls)
                child_class = cls.name

        elif node.type == "import_statement":
            imp = self.extract_import(node)
            if imp:
                document.imports.append(imp)

        elif node.type == "import_from_statement":
            imp = self.extract_from_import(node)
            if imp:
                document.imports.append(imp)

        for child in node.children:
            self.traverse(child, document,child_class, depth+1)
    
    def extract_function(self, node, class_name: str | None) -> Optional[Function]:
        name_node= node.child_by_field_name('name')
        if name_node is None:
            return None

        return Function(
            name= name_node.text.decode('utf-8'),
            class_name = class_name,
            start_byte= node.start_byte,
            end_byte= node.end_byte
        )
    def extract_class(self, node) -> Optional[Class]:
        name_node = node.child_by_field_name('name')
        if name_node is None:
            return None
        
        return Class(
            name = name_node.text.decode('utf-8'),
            start_byte= node.start_byte,
            end_byte= node.end_byte
        )
    def extract_import(self, node) -> Optional[Import]:

        for child in node.children:
            if child.type == "dotted_name":
                return Import(
                    module=child.text.decode("utf-8")
                )

        return None
    def extract_from_import(self, node) -> Optional[Import]:
        dotted_names = [
            child for child in node.children
            if child.type == "dotted_name"
        ]

        if not dotted_names:
            return None

        return Import(
            module=dotted_names[0].text.decode("utf-8")
        )
    
    def parse_document(self, document:Document) -> Document:
        parser = self.parsers.get(document.path.suffix)
        if parser is None:
            return document
        
        tree = parser.parse(document.content.encode("utf-8"))
        self.traverse(tree.root_node, document, current_class=None)
        return document
    self.parsers = {
            ".py": python_parser,
        }

    def traverse(self, node, document,current_class: str | None = None, depth=0):
        # print("  " * depth + node.type)
        child_class = current_class
        if node.type == 'function_definition':
            function = self.extract_function(node, child_class)
            if function:
                document.functions.append(function)
        
        elif node.type == 'class_definition':
            cls = self.extract_class(node)
            if cls:
                document.classes.append(cls)
                child_class = cls.name

        elif node.type == "import_statement":
            imp = self.extract_import(node)
            if imp:
                document.imports.append(imp)

        elif node.type == "import_from_statement":
            imp = self.extract_from_import(node)
            if imp:
                document.imports.append(imp)

        for child in node.children:
            self.traverse(child, document,child_class, depth+1)
    
    def extract_function(self, node, class_name: str | None) -> Optional[Function]:
        name_node= node.child_by_field_name('name')
        if name_node is None:
            return None

        return Function(
            name= name_node.text.decode('utf-8'),
            class_name = class_name,
            start_byte= node.start_byte,
            end_byte= node.end_byte
        )
    def extract_class(self, node) -> Optional[Class]:
        name_node = node.child_by_field_name('name')
        if name_node is None:
            return None
        
        return Class(
            name = name_node.text.decode('utf-8'),
            start_byte= node.start_byte,
            end_byte= node.end_byte
        )
    def extract_import(self, node) -> Optional[Import]:

        for child in node.children:
            if child.type == "dotted_name":
                return Import(
                    module=child.text.decode("utf-8")
                )

        return None
    def extract_from_import(self, node) -> Optional[Import]:
        dotted_names = [
            child for child in node.children
            if child.type == "dotted_name"
        ]

        if not dotted_names:
            return None

        return Import(
            module=dotted_names[0].text.decode("utf-8")
        )
    
    def parse_document(self, document:Document) -> Document:
        parser = self.parsers.get(document.path.suffix)
        if parser is None:
            return document
        
        tree = parser.parse(document.content.encode("utf-8"))
        self.traverse(tree.root_node, document, current_class=None)
        return document
