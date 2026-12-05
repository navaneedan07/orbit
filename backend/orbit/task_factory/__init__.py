"""Modules B, C, D, E: Task Discovery, Contract, Reference Patch, and Test Generators."""

from orbit.task_factory.contract import TaskContractGenerator
from orbit.task_factory.discovery import DuplicateDetector, TaskDiscoveryEngine
from orbit.task_factory.reference import ReferenceImplementationGenerator
from orbit.task_factory.tests_gen import TestGenerationEngine

__all__ = [
    "DuplicateDetector",
    "ReferenceImplementationGenerator",
    "TaskContractGenerator",
    "TaskDiscoveryEngine",
    "TestGenerationEngine",
]
