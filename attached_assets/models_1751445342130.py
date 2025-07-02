import torch
import torch.nn as nn
import torch.nn.functional as F
from collections import OrderedDict
import numpy as np


class Model(nn.Module):

    def init_weights(self, m):
        if isinstance(m, nn.Linear) or isinstance(m, nn.Conv2d):
            torch.nn.init.xavier_uniform(m.weight)
            m.bias.data.fill_(0.01)
    
    def __init__(self):
        super(Model, self).__init__()
        # Input normalization
        self.normalize = nn.BatchNorm2d(1)
        
        self.conv1 = nn.Sequential(OrderedDict([
            ('Conv', nn.Conv2d(1, 64, (5, 3), padding=(2, 1), stride=(1, 1), dilation=(1, 1))),
            ('BN', nn.BatchNorm2d(64, affine=True)),
            ('ReLU', nn.ReLU()),
            ('Max-Pool', nn.MaxPool2d((2,1)))
        ]))
        self.conv1 = self.conv1.apply(self.init_weights)
        
        self.conv2 = nn.Sequential(OrderedDict([
            ('Conv', nn.Conv2d(64, 128, (5, 3), padding=(2, 1), stride=(1, 1), dilation=(1, 1))), 
            ('BN', nn.BatchNorm2d(128, affine=True)),
            ('ReLU', nn.ReLU()),
            ('Max-Pool', nn.MaxPool2d((2,1))) 
        ]))
        self.conv2 = self.conv2.apply(self.init_weights)

        self.DropOut = nn.Dropout(p=0.3)
        self.FC = nn.Linear(15360, 2)
        self.init_weights(self.FC)
        # Removed softmax as CrossEntropyLoss will handle it

    def forward(self, x): 
        x = self.normalize(x)
        x = self.conv1(x)
        x = self.conv2(x)
        x = self.DropOut(x.view(x.shape[0], -1))
        x = self.FC(x)
        return x
    

class Model20d(nn.Module):
    def __init__(self):
        super().__init__()
        self.layer1 = nn.Sequential(
            nn.Conv2d(1, 64, kernel_size=(5,3), stride=(3,1), dilation=(2,1), padding=(12,1)),
            nn.BatchNorm2d(64),
            nn.LeakyReLU(negative_slope=0.01, inplace=True),
            nn.MaxPool2d((2, 1), stride=(2, 1)),
        )
        self.layer2 = nn.Sequential(
            nn.Conv2d(64, 128, kernel_size=(5,3), stride=(3,1), dilation=(2,1), padding=(12,1)),
            nn.BatchNorm2d(128),
            nn.LeakyReLU(negative_slope=0.01, inplace=True),
            nn.MaxPool2d((2, 1), stride=(2, 1)),
        )
        self.layer3 = nn.Sequential(
            nn.Conv2d(128, 256, kernel_size=(5,3), stride=(3,1), dilation=(2,1), padding=(12,1)),
            nn.BatchNorm2d(256),
            nn.LeakyReLU(negative_slope=0.01, inplace=True),
            nn.MaxPool2d((2, 1), stride=(2, 1)),
        )
        self.fc1 = nn.Sequential(
            nn.Dropout(p=0.5),
            nn.Linear(46080, 2),
        )
        self.softmax = nn.Softmax(dim=1)
       
    def forward(self, x):
        x = x.reshape(-1,1,64,60)
        x = self.layer1(x)
        x = self.layer2(x)
        x = self.layer3(x)
        x = x.reshape(-1,46080)
        x = self.fc1(x)
        #x = self.softmax(x)
        return x
    # def init_weights(self, m):
    #     if isinstance(m, nn.Linear) or isinstance(m, nn.Conv2d):
    #         torch.nn.init.xavier_uniform(m.weight)
    #         m.bias.data.fill_(0.01)
    
    # def __init__(self):
    #     super(Model20d, self).__init__()

    #     self.normalize = nn.BatchNorm2d(1)
    #     self.conv1 = nn.Sequential(OrderedDict([
    #         ('Conv', nn.Conv2d(1, 64, (5, 3), padding=(3, 1), stride=(3, 1), dilation=(2, 1))), # output size: [N, 64, 21, 60]
    #         ('BN', nn.BatchNorm2d(64, affine=True)),
    #         ('ReLU', nn.ReLU()),
    #         ('Max-Pool', nn.MaxPool2d((2,1))) # output size: [N, 64, 10, 60]
    #     ]))
    #     self.conv1 = self.conv1.apply(self.init_weights)
        
    #     self.conv2 = nn.Sequential(OrderedDict([
    #         ('Conv', nn.Conv2d(64, 128, (5, 3), padding=(3, 1), stride=(1, 1), dilation=(1, 1))), # output size: [N, 128, 12, 60]
    #         ('BN', nn.BatchNorm2d(128, affine=True)),
    #         ('ReLU', nn.ReLU()),
    #         ('Max-Pool', nn.MaxPool2d((2,1))) # output size: [N, 128, 6, 60]
    #     ]))
    #     self.conv2 = self.conv2.apply(self.init_weights)
        
    #     self.conv3 = nn.Sequential(OrderedDict([
    #         ('Conv', nn.Conv2d(128, 256, (5, 3), padding=(2, 1), stride=(1, 1), dilation=(1, 1))), # output size: [N, 256, 6, 60]
    #         ('BN', nn.BatchNorm2d(256, affine=True)),
    #         ('ReLU', nn.ReLU()),
    #         ('Max-Pool', nn.MaxPool2d((2,1))) # output size: [N, 256, 3, 60]
    #     ]))
    #     self.conv3 = self.conv3.apply(self.init_weights)

    #     self.DropOut = nn.Dropout(p=0.5)
    #     self.FC = nn.Linear(46080, 2)
    #     self.init_weights(self.FC)
    #     self.Softmax = nn.Softmax(dim=1)

    # def forward(self, x): # input: [N, 64, 60]
    #     x = self.conv1(x) # output size: [N, 64, 10, 60]
    #     x = self.conv2(x) # output size: [N, 128, 6, 60]
    #     x = self.conv3(x) # output size: [N, 256, 3, 60]
    #     x = self.DropOut(x.view(x.shape[0], -1))
    #     x = self.FC(x) # output size: [N, 2]
    #     x = self.Softmax(x)
        
    #     return x
    #-----------------------------------------------------------------------------------------
    # def init_weights(self, m):
    #     if isinstance(m, nn.Linear) or isinstance(m, nn.Conv2d):
    #         torch.nn.init.xavier_uniform_(m.weight)
    #         m.bias.data.fill_(0.01)
    
    # def __init__(self):
    #     super(Model20d, self).__init__()
    #     # Input normalization
    #     self.normalize = nn.BatchNorm2d(1)
        
    #     self.conv1 = nn.Sequential(OrderedDict([
    #         ('Conv', nn.Conv2d(1, 32, (3, 3), padding=(1, 1), stride=(1, 1))),
    #         ('BN', nn.BatchNorm2d(32, affine=True)),
    #         ('ReLU', nn.ReLU()),
    #         ('Max-Pool', nn.MaxPool2d((2, 2)))
    #     ]))
    #     self.conv1 = self.conv1.apply(self.init_weights)
        
    #     self.conv2 = nn.Sequential(OrderedDict([
    #         ('Conv', nn.Conv2d(32, 64, (3, 3), padding=(1, 1), stride=(1, 1))),
    #         ('BN', nn.BatchNorm2d(64, affine=True)),
    #         ('ReLU', nn.ReLU()),
    #         ('Max-Pool', nn.MaxPool2d((2, 2)))
    #     ]))
    #     self.conv2 = self.conv2.apply(self.init_weights)
        
    #     self.conv3 = nn.Sequential(OrderedDict([
    #         ('Conv', nn.Conv2d(64, 128, (3, 3), padding=(1, 1), stride=(1, 1))),
    #         ('BN', nn.BatchNorm2d(128, affine=True)),
    #         ('ReLU', nn.ReLU()),
    #         ('Max-Pool', nn.MaxPool2d((2, 2)))
    #     ]))
    #     self.conv3 = self.conv3.apply(self.init_weights)

    #     self.DropOut = nn.Dropout(p=0.3)
    #     self.FC = nn.Linear(7168, 2)
    #     self.init_weights(self.FC)
    #     # Removed softmax as we'll use CrossEntropyLoss

    # def forward(self, x):  # input: [N, 1, 64, 60]
    #     x = self.normalize(x)  # Normalize input
    #     x = self.conv1(x)  # [N, 32, 32, 30]
    #     x = self.conv2(x)  # [N, 64, 16, 15]
    #     x = self.conv3(x)  # [N, 128, 8, 7]
    #     x = self.DropOut(x.view(x.shape[0], -1))  # Flatten to [N, 7168]
    #     x = self.FC(x)
    #     return x  # Return logits directly

class ResidualBlock(nn.Module):
    def __init__(self, in_channels, out_channels, stride=1):
        super(ResidualBlock, self).__init__()
        self.conv1 = nn.Conv2d(in_channels, out_channels, kernel_size=3, stride=stride, padding=1, bias=False)
        self.bn1 = nn.BatchNorm2d(out_channels)
        self.conv2 = nn.Conv2d(out_channels, out_channels, kernel_size=3, stride=1, padding=1, bias=False)
        self.bn2 = nn.BatchNorm2d(out_channels)
        
        self.shortcut = nn.Sequential()
        if stride != 1 or in_channels != out_channels:
            self.shortcut = nn.Sequential(
                nn.Conv2d(in_channels, out_channels, kernel_size=1, stride=stride, bias=False),
                nn.BatchNorm2d(out_channels)
            )
        
    def forward(self, x):
        out = F.relu(self.bn1(self.conv1(x)))
        out = self.bn2(self.conv2(out))
        out += self.shortcut(x)
        out = F.relu(out)
        return out